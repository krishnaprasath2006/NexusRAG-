"""Repeatable real-model retrieval/generation benchmark in isolated local storage."""
import argparse
import importlib.metadata
import json
import os
import platform
import re
import statistics
import threading
import time
from pathlib import Path

import httpx
import psutil
from acceptance import Acceptance, ROOT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--generation-limit', type=int, default=31)
    parser.add_argument('--port', type=int, default=8012)
    args = parser.parse_args()
    test = Acceptance(args.port)
    test.env.update(ENABLE_RERANKER='true', MODELS_OFFLINE='true', HF_HUB_OFFLINE='1', LLM_NUM_GPU='0', MODEL_THREADS='2')
    report = test.report
    report.update(kind='benchmark', generation_limit=args.generation_limit,
                  measurement='CPU only; 0.5-second sampled process RSS; backend tree + Ollama processes, excluding browser/UI/OS. Warm embedding cache after ingestion. No LLM judge.',
                  correctness_method='Reference-term coverage is a deterministic proxy, not human semantic correctness.',
                  semantic_answer_correctness='NOT MEASURED', first_token_latency='NOT MEASURED',
                  packages={name: importlib.metadata.version(name) for name in ('fastembed','onnxruntime','faiss-cpu','numpy','langgraph')},
                  hardware={'platform': platform.platform(), 'cpu': platform.processor(), 'logical_cpus': os.cpu_count(),
                            'physical_ram_gib': round(psutil.virtual_memory().total/1024**3, 3)},
                  methods={})
    samples = []
    finished = threading.Event()
    def monitor():
        while not finished.wait(.5):
            processes = []
            try:
                parent = psutil.Process(test.process.pid)
                processes = [parent, *parent.children(recursive=True)]
            except (psutil.Error, AttributeError):
                pass
            for process in psutil.process_iter(['name']):
                if (process.info['name'] or '').lower() == 'ollama.exe':
                    processes.append(process)
            rss = 0
            for process in {p.pid: p for p in processes}.values():
                try: rss += process.memory_info().rss
                except psutil.Error: pass
            samples.append(rss/1024**2)
    try:
        test.start()
        threading.Thread(target=monitor, daemon=True).start()
        tags = httpx.get('http://127.0.0.1:11434/api/tags', trust_env=False).json()
        report['model'] = next(m for m in tags['models'] if m['name']=='qwen2.5:1.5b-instruct-q4_K_M')
        report['model']['weight_bytes'] = report['model']['size']
        test.call('POST', '/auth/bootstrap', 201, json={'bootstrap_token':test.token, 'email':'benchmark@example.test',
                  'password':test.password, 'display_name':'Synthetic Benchmark'})
        kb = test.call('POST','/knowledge-bases',201,json={'name':'Synthetic Evaluation'})['id']
        names = ['deployment_runbook.md','credential_rotation.md','security_handbook.md','incident_reference.txt','support_sla.csv']
        start = time.perf_counter()
        sizes = 0
        for name in names:
            content = (ROOT/'demo_data'/name).read_bytes()
            sizes += len(content)
            test.upload(kb,name,content)
        duration = time.perf_counter()-start
        stats = test.call('GET',f'/knowledge-bases/{kb}/stats')
        report['indexing'] = {'files':len(names),'bytes':sizes,'seconds':round(duration,3),'chunks':stats['chunks'],
                              'chunks_per_second': round(stats['chunks']/duration,3)}
        print('Running all 31 retrieval queries across four configurations.',flush=True)
        report['retrieval'] = test.call('POST','/evaluations/run',201,json={'kb_id':kb})
        queries = json.loads((ROOT/'demo_data/gold_queries.json').read_text())
        labels = json.loads((ROOT/'demo_data/gold_answers.json').read_text())
        normalize = lambda text: ' '.join(text.lower().split())
        for method, mode in [('dense','dense'),('hybrid','hybrid'),('hybrid_rerank','advanced'),('adaptive','agentic')]:
            rows = []
            for index,(query,label) in enumerate(list(zip(queries,labels))[:args.generation_limit]):
                session = test.call('POST','/chat/sessions',201,json={'kb_id':kb})['id']
                start = time.perf_counter()
                answer = test.call('POST',f'/chat/sessions/{session}/messages',201,json={'query':query['query'],'mode':mode})
                evidence = []
                for citation in answer['citations']:
                    response = test.client.get(citation['viewer_url'])
                    if response.status_code == 200: evidence.append(response.json()['highlight'])
                claims = [re.sub(r'\[S\d+\]', '', part).strip() for part in answer['answer'].split('\n\n')] if not answer['abstained'] else []
                supported = all(any(normalize(claim) in normalize(source) for source in evidence) for claim in claims)
                terms = label['answer_terms']
                coverage = sum(term.lower() in answer['answer'].lower() for term in terms)/len(terms) if terms else None
                rows.append({'query':query['query'], 'answer':answer['answer'], 'abstained':answer['abstained'],
                             'expected_abstention':bool(query.get('should_abstain')), 'reference_term_coverage':coverage,
                             'citations_valid':len(evidence)==len(answer['citations']), 'exact_quote_supported':supported,
                             'latency_ms':round((time.perf_counter()-start)*1000,2), 'generation_metrics':answer.get('generation_metrics',{}),
                             'trace':answer.get('trace',[])})
                report['methods'][method] = {'queries':len(rows),'rows':rows}
                test.save()
                print(f'{method} generation {index+1}/{min(args.generation_limit,len(queries))}',flush=True)
            measured = [row['reference_term_coverage'] for row in rows if row['reference_term_coverage'] is not None]
            generated = [row for row in rows if not row['abstained']]
            report['methods'][method].update(
                reference_term_coverage=round(statistics.mean(measured),4) if measured else 'NOT MEASURED',
                abstention_correctness=sum(r['abstained']==r['expected_abstention'] for r in rows)/len(rows) if rows else 'NOT MEASURED',
                citation_validity=sum(r['citations_valid'] for r in generated)/len(generated) if generated else 'NOT MEASURED',
                exact_quote_support=sum(r['exact_quote_supported'] for r in generated)/len(generated) if generated else 'NOT MEASURED',
                unsupported_answer_count=sum(not r['exact_quote_supported'] for r in generated),
                end_to_end_p50_ms=statistics.median(r['latency_ms'] for r in rows) if rows else 'NOT MEASURED')
        report['status']='PASS'
    except Exception as exc:
        report['status']='FAIL'
        report['error']=str(exc)
        print('Benchmark failed:',exc,flush=True)
    finally:
        finished.set()
        report['sampled_backend_and_ollama_peak_rss_mib']=round(max(samples),2) if samples else 'NOT MEASURED'
        test.stop()
        test.save()
        lines=['# Local benchmark', '',f"Status: {report['status']}",f"Timestamp: {report['timestamp']}",'',report['measurement'],'',report['correctness_method'],'']
        lines += ['| Configuration | Recall@5 | Recall@10 | Precision@5 | MRR@10 | Retrieval p50 ms |','|---|---:|---:|---:|---:|---:|']
        for method in report.get('retrieval',{}).get('methods',[]):
            lines.append('| '+' | '.join(str(method.get(k,'NOT MEASURED')) for k in ('method','recall_at_5','recall_at_10','precision_at_5','mrr_at_10','latency_p50_ms'))+' |')
        lines += ['', '| Configuration | Reference-term coverage | Abstention accuracy | Exact quote support | E2E p50 ms |','|---|---:|---:|---:|---:|']
        for method,data in report['methods'].items():
            lines.append('| '+method+' | '+' | '.join(str(data.get(k,'NOT MEASURED')) for k in ('reference_term_coverage','abstention_correctness','exact_quote_support','end_to_end_p50_ms'))+' |')
        lines += ['',f"Sampled backend + Ollama peak RSS: {report['sampled_backend_and_ollama_peak_rss_mib']} MiB.",
                  'First-token latency and human semantic correctness: NOT MEASURED.',
                  'See JSON for every query, model digest, hardware, package versions, and inference token rates.']
        (test.directory/'report.md').write_text('\n'.join(lines),encoding='utf-8')
        print('Report:',test.directory/'report.json',flush=True)
    return int(report['status']!='PASS')

if __name__=='__main__': raise SystemExit(main())
