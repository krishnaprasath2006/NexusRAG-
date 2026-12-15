"""Exercise the real React UI in a dedicated local agent-browser session.

Requires agent-browser CLI and its local Chromium installation. Secrets are sent
through stdin, not process arguments or screenshots. Only synthetic data is used.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path
from acceptance import Acceptance, ROOT


def main():
    parser = argparse.ArgumentParser(description="Real isolated browser acceptance")
    parser.add_argument("--compiled", action="store_true", help="Serve the built UI from FastAPI instead of Vite")
    args = parser.parse_args()
    test = Acceptance(8013)
    test.env.update(MODELS_OFFLINE='true', HF_HUB_OFFLINE='1', BACKEND_PORT='8013', FRONTEND_PORT='5174',
                    SERVE_FRONTEND='true' if args.compiled else 'false')
    test.report["ui_mode"] = "compiled" if args.compiled else "vite"
    cli = shutil.which('agent-browser.cmd') or shutil.which('agent-browser')
    if not cli: raise RuntimeError('Install agent-browser and its browser before running UI acceptance.')
    session='nexusrag-ui-acceptance'
    def browser(*args, script=None):
        result=subprocess.run([cli,'--session',session,*args],input=script,text=True,encoding='utf-8',
                              capture_output=True,timeout=180,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode:
            raise RuntimeError(f'Browser {args[0]} failed: {result.stderr[:400]}')
        return result.stdout
    def fill_secret_fields(fields):
        script='''(() => { const fields = %s; for (const [name,value] of Object.entries(fields)) {
          const el=document.querySelector('input[name="'+name+'"]'); if(!el) throw new Error('Missing field');
          Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(el,value);
          el.dispatchEvent(new Event('input',{bubbles:true})); el.dispatchEvent(new Event('change',{bubbles:true}));
        } return true; })()''' % json.dumps(fields)
        browser('eval','--stdin',script=script)
    frontend=None
    frontlog=None
    try:
        test.start()
        if args.compiled:
            root = test.client.get("/")
            test.check("Compiled UI with same-origin CSP", root.status_code == 200 and
                       "NexusRAG" in root.text and "script-src 'self'" in root.headers.get("content-security-policy", ""))
        else:
            with socket.socket() as probe:
                if probe.connect_ex(('127.0.0.1',5174))==0: raise RuntimeError('Test frontend port 5174 is occupied.')
            frontlog=(test.directory/'frontend.log').open('w',encoding='utf-8')
            frontend=subprocess.Popen([shutil.which('node'), 'node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5174','--strictPort','--bypass-lock'],
                                      cwd=ROOT/'frontend',env=test.env,stdout=frontlog,stderr=frontlog,
                                      creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            deadline=time.monotonic()+30
            while time.monotonic()<deadline:
                if frontend.poll() is not None: raise RuntimeError('Test frontend exited; inspect its frontend.log.')
                with socket.socket() as probe:
                    if probe.connect_ex(('127.0.0.1',5174))==0: break
                time.sleep(.2)
            else: raise RuntimeError('Test frontend did not become ready; inspect its frontend.log.')
        browser('open',test.url if args.compiled else 'http://127.0.0.1:5174')
        browser('wait','--text','Create your workspace')
        fill_secret_fields({'bootstrap_token':test.token,'display_name':'UI Acceptance Owner','email':'ui-owner@example.test','password':test.password})
        browser('find','role','button','click','--name','Create owner account')
        browser('wait','--text','Start with a knowledge base')
        test.check('Browser first-run owner setup',True)
        browser('find','label','Name','fill','Engineering Runbooks')
        browser('find','role','button','click','--name','Create knowledge base')
        test.call('POST','/auth/login',json={'email':'ui-owner@example.test','password':test.password})
        kb=test.call('GET','/knowledge-bases')[0]['id']
        test.check('Browser knowledge base creation persists',test.call('GET',f'/knowledge-bases/{kb}')['name']=='Engineering Runbooks')
        # A toast only proves that POST succeeded. Verify React selected the new KB.
        selected_expr = ("document.querySelector('select[aria-label=\\\"Knowledge base\\\"]')?.value === "
                         + json.dumps(kb) + " && !document.querySelector('.empty-workspace')")
        browser('wait','--fn',selected_expr,'--timeout','30000')
        browser('find','role','button','click','--name','Documents','--exact')
        browser('wait','--text','Drop source documents here')
        fixture=test.directory/'browser-runbook.txt'
        fixture.write_text('AsterRelay server error HTTP 503 is caused by a readiness probe port mismatch. '
                           'The probe points to port 8081 while AsterRelay listens on port 8080. '
                           'Change the staging probe to port 8080, redeploy the canary, and verify /ready returns HTTP 200. '
                           'Historical incident AR-503-042 documented this correction.',encoding='utf-8')
        browser('upload','#document-input',str(fixture))
        browser('wait','--fn',"Array.from(document.querySelectorAll('.document-row')).some("
                "row => row.textContent.includes('browser-runbook.txt') && row.textContent.includes('Indexed'))",
                '--timeout','300000')
        test.check('Browser upload and indexing progress',bool(test.call('GET',f'/knowledge-bases/{kb}/documents')))
        browser('screenshot',str(test.directory/'documents.png'))
        browser('find','role','button','click','--name','Ask the archive','--exact')
        browser('find','label','Your question','fill','What caused the documented server error, and how should it be resolved?')
        browser('find','role','button','click','--name','Send question')
        browser('wait','--fn',"document.querySelectorAll('.citation-inline button').length > 0",'--timeout','120000')
        browser('click','.citation-inline button')
        browser('wait','--text','Source passage')
        test.check('Browser answer and source viewer','8080' in browser('get','text','.source-content'))
        browser('screenshot',str(test.directory/'source.png'))
        browser('find','role','button','click','--name','Close source')
        browser('screenshot',str(test.directory/'chat.png'))
        for label,expected in [('Incident desk','Describe what happened'),('Evaluation','Compare retrieval on labeled questions.'),
                               ('People & access','Members of Engineering Runbooks'),('Local settings','Local inference'),('Overview','Your evidence desk')]:
            browser('find','role','button','click','--name',label,'--exact')
            browser('wait','--text',expected)
            test.check('Browser page: '+label,True)
        browser('click','button[title="Sign out"]')
        browser('wait','--text','Welcome back')
        fill_secret_fields({'email':'ui-owner@example.test','password':test.password})
        browser('find','role','button','click','--name','Sign in','--exact')
        browser('wait','--text','Your evidence desk')
        test.check('Browser logout and login',True)
        errors=browser('errors').strip()
        test.check('No browser JavaScript exceptions',not errors,errors)
        test.report['status']='PASS'
    except Exception as exc:
        test.report['status']='FAIL';test.report['error']=str(exc)
        print('FAIL:',str(exc).encode('ascii','backslashreplace').decode('ascii'),flush=True)
        try: (test.directory/'browser-snapshot.txt').write_text(browser('snapshot','-i'),encoding='utf-8')
        except Exception: pass
    finally:
        try: browser('close')
        except Exception: pass
        if frontend and frontend.poll() is None:
            subprocess.run(['taskkill','/PID',str(frontend.pid),'/T','/F'],capture_output=True)
        if frontlog: frontlog.close()
        test.stop();test.save()
        print('Report:',test.directory/'report.json',flush=True)
    return int(test.report['status']!='PASS')

if __name__=='__main__': raise SystemExit(main())
