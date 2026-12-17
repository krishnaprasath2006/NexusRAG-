# NexusRAG Edge AI | Windows quick start

Use **Extract All** into a new short, writable folder such as D:\NexusDemo. Keep previous installations, backups and unfinished work separate. Open the extracted folder in File Explorer. The compiled ZIP includes the web interface. A GitHub source checkout also needs Node.js 24 to build it.

## Before the interview

1. Install [Python 3.11 x64](https://www.python.org/downloads/windows/) with the Windows py launcher and [Ollama for Windows](https://ollama.com/download/windows). Open Ollama. Close any previous NexusRAG server.
2. While online, double-click **Prepare-Models.cmd**. Wait for both BGE-small and Ollama to be confirmed. Python dependencies and missing model weights download here. The Qwen model alone is about 986 MB. Allow several GB of free space. You can repeat this step after an interrupted download.
3. Double-click **Open-NexusRAG.cmd**. Keep its window open. Your default browser opens on this PC. Enter your name, email and a unique password of at least six characters. Use a longer password for sensitive files. No email verification or command entry is needed for local setup.
4. Create a knowledge base called **Engineering Runbooks**. In **Documents**, upload **demo_data/deployment_runbook.md**. Wait for **Indexed**. Use the sample data for the interview.
5. Test the demo before disconnecting the internet. Leave Ollama running. Use **Stop-NexusRAG.cmd** in the same folder to end the session. Open again with **Open-NexusRAG.cmd**.

## A 90-second demo

- In **Ask the archive**, select **Hybrid** and ask **What should I check first for a 503 after deployment?**
- Open the citation. Point out the reverse proxy upstream health check, configured port and readiness endpoint in the original passage.
- Ask **What caused the undocumented lunar reactor incident MOON-999?** Show how the app handles missing evidence.
- Select **Search only** and search for **readiness endpoint**. This uses the local embedding model and keyword index without generating a chat answer. The results are temporary.
- For a quick second example, sign out and select **Continue as Guest**. Ask **How long are backups kept?** Open the 14-day reference. Guest data is synthetic and separate.

Explain the design in one sentence. "I combine meaning-based search with keyword search, then let a small local model pick authorized passages so the reader can check the original wording."

## Existing accounts and troubleshooting

- A fresh folder creates a separate workspace. It leaves the previous installation unchanged. To change an existing owner, first back up that installation and update its code. Stop its server and double-click **Set-New-Account.cmd** in the updated folder that contains its original .env and data. Save a different email and password in the browser. This preserves documents and invalidates old login credentials and sessions after a verified database backup. Only use this feature on a Windows account you control. Keep the installation, .env and backups private.
- For a busy port, close the previous NexusRAG window or use its matching stop file. Fresh installs can select another port. An existing installation keeps its configured port. Never terminate unrelated services.
- If the window reports an error, it waits for a keypress. Check that all files were extracted, Python 3.11 with the py launcher is installed and Ollama is open. If AI is down, use Search only after the documents have been indexed.
- Use the desktop app on localhost. Keep it off public networks. See [validation and limits](docs/RELEASE_VALIDATION.md) and the [interview guide](docs/INTERVIEW_GUIDE.md).


## Interview-day fallback

If model generation is unavailable, do not claim a successful chat demo. Check Ollama with `ollama list` and `ollama ps`, confirm the configured Qwen tag is installed, and leave Ollama running. You can still demonstrate **Search only** after the sample document is indexed. Explain clearly that keyword/vector retrieval is available independently of local LLM generation.

Use only repository synthetic demo documents in an interview. Do not upload confidential employer or customer files.
