"""Build FetchJAV_Qwen_API.ipynb with an embedded copy of qwen_api.py.

Run ``python colab/build_notebook.py`` after editing this file or qwen_api.py.
"""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTEBOOK = HERE / 'FetchJAV_Qwen_API.ipynb'

INTRO = '''# FetchJAV: tradução de legendas com Qwen

Este notebook roda o Qwen na GPU e cria uma API com chave para o FetchJAV. Ele recebe **só o texto das legendas**, nunca o vídeo ou o áudio.

**Antes de usar:**
- **Regras do Colab:** em todos os planos, o Colab proíbe serviços web que não façam parte do uso interativo, e uma API por túnel pode cair nessa regra. O plano gratuito tem ainda mais limites. Leia as [regras](https://research.google.com/colaboratory/faq.html) e decida se quer usar: a sessão pode ser encerrada e sua conta pode sofrer restrições. O notebook não tenta burlar limites. Os mesmos passos podem ser adaptados para outra máquina Linux com GPU NVIDIA.
- **Privacidade:** o texto passa pelo túnel da Cloudflare e é processado na máquina do Colab.
- **Chave:** ela aparece na saída da etapa 5. Não compartilhe o notebook com essa saída.

**Como usar:** escolha uma GPU em *Ambiente de execução > Alterar o tipo* e rode as células em ordem. Quando terminar, rode a etapa 7.
'''

CONFIG = '''#@title 1. Configuração
import os, secrets, subprocess

MODEL = "Qwen/Qwen2.5-7B-Instruct-AWQ"  #@param {type:"string"}
#@markdown Deixe vazio para usar a versão mais recente. Se a GPU não aceitar CUDA 13, tente `0.32.0`.
VLLM_VERSION = ""  #@param {type:"string"}

subprocess.run(["nvidia-smi"], check=True)  # falha se não houver GPU

# Opcional: crie o segredo FETCHJAV_API_KEY no Colab para repetir a mesma chave.
try:
    from google.colab import userdata
    API_KEY = (userdata.get("FETCHJAV_API_KEY") or "").strip()
except Exception:
    API_KEY = ""
API_KEY = API_KEY or secrets.token_urlsafe(32)
if len(API_KEY) < 24:
    raise ValueError("FETCHJAV_API_KEY precisa ter pelo menos 24 caracteres")
print("Configuração pronta.")
'''

INSTALL = '''#@title 2. Instalar o vLLM e o cloudflared (demora alguns minutos)
# O vLLM fica em um ambiente separado para não mexer nos pacotes do Colab.
VENV = "/content/vllm-env"
subprocess.run(["pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "venv", VENV, "--python", "3.12", "--seed",
                "--managed-python", "--clear"], check=True)
package = f"vllm=={VLLM_VERSION}" if VLLM_VERSION else "vllm"
subprocess.run(["uv", "pip", "install", "--python", f"{VENV}/bin/python",
                package, "--torch-backend=auto"], check=True)
# Versões antigas podem não ter este comando.
subprocess.run([f"{VENV}/bin/vllm", "download-kernels"], check=not VLLM_VERSION)

subprocess.run([
    "curl", "-fL", "--retry", "3", "-o", "/content/cloudflared",
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
], check=True)
os.chmod("/content/cloudflared", 0o755)
print("Instalação concluída.")
'''

START_MODEL = '''#@title 4. Iniciar o Qwen (a primeira vez baixa o modelo)
import time, urllib.request

def stop(name):
    process = globals().get(name)
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

def log_tail(path, lines=40):
    with open(path, errors="replace") as handle:
        return "".join(handle.readlines()[-lines:])

for name in ("tunnel_process", "api_process", "model_process"):
    stop(name)

with open("/content/vllm.log", "w") as log:
    model_process = subprocess.Popen([
        f"{VENV}/bin/vllm", "serve", MODEL,
        "--host", "127.0.0.1",  # só a API com chave fica exposta
        "--port", "8000",
        "--dtype", "half",      # a T4 não aceita bfloat16
        "--max-model-len", "8192",
        "--gpu-memory-utilization", "0.85",
    ], stdout=log, stderr=subprocess.STDOUT)

deadline = time.time() + 20 * 60
while True:
    if model_process.poll() is not None:
        print(log_tail("/content/vllm.log"))
        raise RuntimeError("O vLLM parou. Veja o log acima.")
    try:
        urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=5).close()
        break
    except OSError:
        pass
    if time.time() > deadline:
        print(log_tail("/content/vllm.log"))
        stop("model_process")
        raise TimeoutError("O modelo não iniciou em 20 minutos.")
    time.sleep(5)
print("Qwen pronto.")
'''

START_API = '''#@title 5. Iniciar a API e o túnel
import re, sys

for name in ("tunnel_process", "api_process"):
    stop(name)

with open("/content/api.log", "w") as log:
    api_process = subprocess.Popen(
        [sys.executable, "/content/qwen_api.py"],
        env={**os.environ, "FETCHJAV_API_KEY": API_KEY, "QWEN_MODEL": MODEL},
        stdout=log, stderr=subprocess.STDOUT)
time.sleep(2)
if api_process.poll() is not None:
    print(log_tail("/content/api.log"))
    raise RuntimeError("A API não iniciou.")

with open("/content/tunnel.log", "w") as log:
    tunnel_process = subprocess.Popen(
        ["/content/cloudflared", "tunnel", "--no-autoupdate",
         "--url", "http://127.0.0.1:8001"],
        stdout=log, stderr=subprocess.STDOUT)

PUBLIC_URL = ""
for _ in range(60):
    match = re.search(r"https://[a-z0-9]+(?:-[a-z0-9]+)+\\.trycloudflare\\.com",
                      log_tail("/content/tunnel.log", 200))
    if match:
        PUBLIC_URL = match.group(0)
        break
    if tunnel_process.poll() is not None:
        break
    time.sleep(1)
if not PUBLIC_URL:
    print(log_tail("/content/tunnel.log"))
    stop("tunnel_process")
    raise RuntimeError("O túnel não iniciou.")

print("No FetchJAV, escolha 'OpenAI-compatible API' e o preset 'Qwen (Google Colab)':\\n")
print("URL:   ", PUBLIC_URL + "/v1/chat/completions")
print("Modelo:", MODEL)
print("Chave: ", API_KEY)
'''

SELF_TEST = '''#@title 6. Testar a tradução pela API local
import json

cues = [{"id": 0, "text": "おはようございます。"},
        {"id": 1, "text": "明日は雨が降るそうです。"}]
request = urllib.request.Request(
    "http://127.0.0.1:8001/v1/chat/completions",
    data=json.dumps({
        "model": MODEL,
        "messages": [{"role": "user", "content":
            "Translate these Japanese subtitle cues to English. Return a JSON "
            "array with the same ids, each item with only id and text.\\n"
            + json.dumps(cues, ensure_ascii=False)}],
        "max_tokens": 512,
    }).encode(),
    headers={"Authorization": "Bearer " + API_KEY,
             "Content-Type": "application/json"})
started = time.time()
with urllib.request.urlopen(request, timeout=90) as response:
    answer = json.load(response)
translated = json.loads(answer["choices"][0]["message"]["content"])
assert [item["id"] for item in translated] == [0, 1], translated
print(json.dumps(translated, ensure_ascii=False, indent=2))
print(f"Tempo: {time.time() - started:.1f} s")
'''

STOP = '''#@title 7. Parar tudo
# Depois, use "Desconectar e excluir o ambiente de execução" para liberar a GPU.
for name in ("tunnel_process", "api_process", "model_process"):
    stop(name)
print("API, túnel e modelo parados.")
'''


def _cell(kind, source, number):
    cell = {
        'cell_type': kind,
        'id': f'fetchjav-{number}',
        'metadata': {},
        'source': source.splitlines(keepends=True),
    }
    if kind == 'code':
        cell.update(execution_count=None, outputs=[])
    return cell


def build():
    """Return the notebook as JSON text."""
    api_source = (HERE / 'qwen_api.py').read_text(encoding='utf-8')
    write_api = '%%writefile /content/qwen_api.py\n' + api_source
    sources = [('markdown', INTRO), ('code', CONFIG), ('code', INSTALL),
               ('markdown', '### 3. Salvar o código da API\n'
                            'Rode a célula abaixo.'),
               ('code', write_api), ('code', START_MODEL),
               ('code', START_API), ('code', SELF_TEST), ('code', STOP)]
    notebook = {
        'cells': [_cell(kind, source, number)
                  for number, (kind, source) in enumerate(sources)],
        'metadata': {
            'accelerator': 'GPU',
            'colab': {'gpuType': 'T4', 'provenance': []},
            'kernelspec': {'display_name': 'Python 3', 'name': 'python3'},
            'language_info': {'name': 'python'},
        },
        'nbformat': 4,
        'nbformat_minor': 5,
    }
    return json.dumps(notebook, ensure_ascii=False, indent=1) + '\n'


if __name__ == '__main__':
    NOTEBOOK.write_text(build(), encoding='utf-8', newline='\n')
    print(f'Wrote {NOTEBOOK}')
