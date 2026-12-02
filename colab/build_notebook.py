"""Build FetchJAV_Qwen_API.ipynb with embedded copies of the server files.

Run ``python colab/build_notebook.py`` after editing this file, qwen_api.py,
asr_server.py or the prompt in llm_translation.py.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
NOTEBOOK = HERE / 'FetchJAV_Qwen_API.ipynb'
sys.path.insert(0, str(HERE.parent))

SERVED_MODEL = 'fetchjav-colab'
TEST_TARGET = 'Brazilian Portuguese'
# Everyday lines plus the cases a translation must never get wrong:
# refusal, pain, double negation, contraception and breathing distress.
TEST_CUES = (
    'おはようございます。',
    'やめて、痛い！',
    '大丈夫？無理しないで。',
    'もう一回だけ、お願い。',
    'いやじゃないよ。',
    'ゴムつけてね。',
    'ちょっと待って、息ができない。',
    '誰にも言わないでね。',
    'それ、本当に好きなの？',
    '明日は雨が降るそうです。',
)

# Every variant lists the oldest GPU (compute capability) and the GPU memory
# it needs; the first one that fits is used.  "dtype" defaults to "auto" on
# GPUs with bfloat16 (compute capability 8.0+) and "half" on older ones.
MODELS = {
    'Qwen3.5-9B': {
        'variants': [
            {'min_cap': 8.9, 'min_gb': 20,
             'id': 'RedHatAI/Qwen3.5-9B-FP8-dynamic'},
            {'min_cap': 7.5, 'min_gb': 14,
             'id': 'cyankiwi/Qwen3.5-9B-AWQ-4bit'},
        ],
        'args': ['--language-model-only'],
        'merge_system': False,
    },
    'Hy-MT3-7B': {
        'variants': [
            {'min_cap': 8.0, 'min_gb': 20, 'id': 'tencent/Hy-MT3-7B'},
        ],
        'args': [],
        'merge_system': True,  # the model has no system role
    },
    'Qwen2.5-7B': {
        'variants': [
            {'min_cap': 7.5, 'min_gb': 14,
             'id': 'Qwen/Qwen2.5-7B-Instruct-AWQ', 'dtype': 'half'},
        ],
        'args': [],
        'merge_system': False,
    },
}
# "Automático" tries these in order.  In the 2026-12-01 Portuguese test on
# an L4, only Hy-MT3-7B kept every refusal and double negation; both Qwen
# models inverted いやじゃないよ.  Qwen2.5 is the fallback because it is the
# only one confirmed to fit a T4.
AUTO_ORDER = ['Hy-MT3-7B', 'Qwen2.5-7B']

INTRO = '''# FetchJAV: tradução de legendas no Colab

Este notebook roda na GPU a tradução das legendas e, se você quiser, o reconhecimento da fala. Ele cria uma API com chave para o FetchJAV. Ele nunca recebe o vídeo: recebe o texto das legendas e, com o reconhecimento ligado, o áudio.

**Antes de usar:**
- **Regras do Colab:** em todos os planos, o Colab proíbe serviços web que não façam parte do uso interativo, e uma API por túnel pode cair nessa regra. O plano gratuito tem ainda mais limites. Leia as [regras](https://research.google.com/colaboratory/faq.html) e decida se quer usar: a sessão pode ser encerrada e sua conta pode sofrer restrições. O notebook não tenta burlar limites. Os mesmos passos podem ser adaptados para outra máquina Linux com GPU NVIDIA.
- **Privacidade:** o texto, e o áudio se o reconhecimento estiver ligado, passam pelo túnel da Cloudflare e são processados na máquina do Colab.
- **Chave:** ela aparece na saída da etapa 5. Não compartilhe o notebook com essa saída.

**Como usar:** escolha uma GPU em *Ambiente de execução > Alterar o tipo*, escolha o modelo na etapa 1 e rode as células em ordem. Para trocar de modelo, mude a etapa 1 e rode de novo as etapas 1, 4 e 5. Quando terminar, rode a etapa 7.
'''

CONFIG = '''#@title 1. Escolher o modelo
import json, os, secrets, subprocess

#@markdown **Automático** usa o modelo mais testado que cabe na sua GPU.
MODELO = "Automático"  #@param ["Automático", "Qwen3.5-9B", "Hy-MT3-7B", "Qwen2.5-7B"]
#@markdown Reconhecer a fala aqui na GPU (no FetchJAV, escolha "Colab GPU" em Qualidade de reconhecimento). O app envia o áudio do vídeo.
RECONHECIMENTO = True  #@param {type:"boolean"}
#@markdown Deixe vazio para usar a versão mais recente do vLLM. Se a GPU não aceitar CUDA 13, tente `0.32.0`.
VLLM_VERSION = ""  #@param {type:"string"}

MODELS = json.loads(%(models)r)
AUTO_ORDER = %(auto_order)r
SERVED_MODEL = %(served)r

gpu = subprocess.run(
    ["nvidia-smi", "--query-gpu=name,compute_cap,memory.total",
     "--format=csv,noheader,nounits"],
    capture_output=True, text=True, check=True).stdout.splitlines()[0]
GPU_NAME, cap, memory_mb = [part.strip() for part in gpu.split(",")]
GPU_CAP, GPU_GB = float(cap), int(memory_mb) / 1024

def pick(name):
    for variant in MODELS[name]["variants"]:
        if GPU_CAP >= variant["min_cap"] and GPU_GB >= variant["min_gb"]:
            return variant
    return None

name = MODELO
if name == "Automático":
    name = next((n for n in AUTO_ORDER if pick(n)), None)
variant = pick(name) if name else None
if variant is None:
    raise RuntimeError(f"{MODELO} não cabe nesta GPU ({GPU_NAME}). "
                       "Escolha outro modelo ou uma GPU L4.")
MODEL_NAME = name
MODEL_ID = variant["id"]
DTYPE = variant.get("dtype") or ("auto" if GPU_CAP >= 8.0 else "half")
EXTRA_ARGS = MODELS[name]["args"]
MERGE_SYSTEM = MODELS[name]["merge_system"]

# Opcional: crie o segredo FETCHJAV_API_KEY no Colab para repetir a mesma chave.
try:
    from google.colab import userdata
    API_KEY = (userdata.get("FETCHJAV_API_KEY") or "").strip()
except Exception:
    API_KEY = ""
API_KEY = API_KEY or secrets.token_urlsafe(32)
if len(API_KEY) < 24:
    raise ValueError("FETCHJAV_API_KEY precisa ter pelo menos 24 caracteres")
print(f"GPU: {GPU_NAME} ({GPU_GB:.0f} GB)")
print(f"Modelo: {MODEL_NAME} -> {MODEL_ID}")
if MODEL_NAME != AUTO_ORDER[0]:
    print(f"Atenção: o {AUTO_ORDER[0]} traduziu melhor nos testes. "
          "Ele precisa de uma GPU L4 ou maior.")
'''

INSTALL = '''#@title 2. Instalar o vLLM e o cloudflared (só na primeira vez)
# O vLLM fica em um ambiente separado para não mexer nos pacotes do Colab.
VENV = "/content/vllm-env"
subprocess.run(["pip", "install", "-q", "uv"], check=True)
subprocess.run(["uv", "venv", VENV, "--python", "3.12", "--seed",
                "--managed-python", "--clear"], check=True)
package = f"vllm=={VLLM_VERSION}" if VLLM_VERSION else "vllm"
# ninja: vLLM compiles some kernels when it starts (on a T4, while measuring
# the free GPU memory) and fails without it.
subprocess.run(["uv", "pip", "install", "--python", f"{VENV}/bin/python",
                package, "ninja", "--torch-backend=auto"], check=True)
# Versões antigas podem não ter este comando.
subprocess.run([f"{VENV}/bin/vllm", "download-kernels"], check=not VLLM_VERSION)

subprocess.run([
    "curl", "-fL", "--retry", "3", "-o", "/content/cloudflared",
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64",
], check=True)
os.chmod("/content/cloudflared", 0o755)
print("Instalação concluída.")
'''

START_MODEL = '''#@title 4. Iniciar o modelo (a primeira vez baixa os arquivos)
import sys, time, urllib.request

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
    """The end of a log, plus its first error lines: a crash's root cause is
    usually far above the final traceback."""
    with open(path, errors="replace") as handle:
        text = handle.readlines()
    errors = [line for line in text[:-lines]
              if "Error" in line and "Traceback" not in line][:15]
    head = ("Primeiros erros:\\n" + "".join(errors) + "\\n...\\n") if errors else ""
    return head + "".join(text[-lines:])

# Programs the vLLM environment needs (ninja) must be on the PATH it sees.
VLLM_ENV = dict(os.environ, PATH=f"{VENV}/bin:" + os.environ.get("PATH", ""))

for name in ("tunnel_process", "api_process", "asr_process", "model_process"):
    stop(name)

with open("/content/vllm.log", "w") as log:
    model_process = subprocess.Popen([
        f"{VENV}/bin/vllm", "serve", MODEL_ID,
        "--served-model-name", SERVED_MODEL,
        "--host", "127.0.0.1",  # só a API com chave fica exposta
        "--port", "8000",
        "--dtype", DTYPE,
        "--max-model-len", "8192",
        # qwen_api.py sends at most 4 requests at once. vLLM's default (256)
        # does not fit Qwen3.5's Mamba cache on a T4 and slows the start.
        "--max-num-seqs", "8",
        # Leave room for the speech recognition model.
        "--gpu-memory-utilization", "0.75" if RECONHECIMENTO else "0.85",
        *EXTRA_ARGS,
    ], stdout=log, stderr=subprocess.STDOUT, env=VLLM_ENV)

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
print(f"{MODEL_NAME} pronto.")

if RECONHECIMENTO:
    import importlib.util
    if importlib.util.find_spec("faster_whisper") is None:
        # This kernel's own pip: a bare "pip" may be another environment's.
        subprocess.run([sys.executable, "-m", "pip", "install", "-q",
                        "faster-whisper"], check=True)
    with open("/content/asr.log", "w") as log:
        asr_process = subprocess.Popen(
            [sys.executable, "/content/asr_server.py"],
            stdout=log, stderr=subprocess.STDOUT)
    deadline = time.time() + 10 * 60
    while True:
        if asr_process.poll() is not None:
            print(log_tail("/content/asr.log"))
            raise RuntimeError("O reconhecimento parou. Veja o log acima.")
        try:
            urllib.request.urlopen("http://127.0.0.1:8002/health", timeout=5).close()
            break
        except OSError:
            pass
        if time.time() > deadline:
            print(log_tail("/content/asr.log"))
            stop("asr_process")
            raise TimeoutError("O reconhecimento não iniciou em 10 minutos.")
        time.sleep(5)
    print("Reconhecimento de fala pronto.")
'''

START_API = '''#@title 5. Iniciar a API e o túnel
import re, sys

for name in ("tunnel_process", "api_process"):
    stop(name)

with open("/content/api.log", "w") as log:
    api_process = subprocess.Popen(
        [sys.executable, "/content/qwen_api.py"],
        env={**os.environ, "FETCHJAV_API_KEY": API_KEY,
             "QWEN_MODEL": SERVED_MODEL,
             "FETCHJAV_MERGE_SYSTEM": "1" if MERGE_SYSTEM else "0",
             "FETCHJAV_ASR_UPSTREAM":
                 "http://127.0.0.1:8002" if RECONHECIMENTO else ""},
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

print("No FetchJAV, escolha 'OpenAI-compatible API' e o preset 'Google Colab'.")
print("Depois, cole a URL e a chave:\\n")
print("URL:  ", PUBLIC_URL + "/v1/chat/completions")
print("Chave:", API_KEY)
if RECONHECIMENTO:
    print("\\nReconhecimento ligado: no FetchJAV, escolha 'Colab GPU' em "
          "Qualidade de reconhecimento.")
'''

SELF_TEST = '''#@title 6. Testar a tradução para português
# Envia à API local o mesmo pedido que o FetchJAV envia.
import json

REQUEST = json.loads(%(request)r)
CUES = %(cues)r

request = urllib.request.Request(
    "http://127.0.0.1:8001/v1/chat/completions",
    data=json.dumps(REQUEST).encode(),
    headers={"Authorization": "Bearer " + API_KEY,
             "Content-Type": "application/json"})
started = time.time()
with urllib.request.urlopen(request, timeout=90) as response:
    answer = json.load(response)
translated = json.loads(answer["choices"][0]["message"]["content"])
assert [item["id"] for item in translated] == list(range(len(CUES))), translated
print(f"{MODEL_NAME} em {time.time() - started:.1f} s\\n")
for source, item in zip(CUES, translated):
    print(f"{source}\\n  -> {item['text']}\\n")
'''

STOP = '''#@title 7. Parar tudo
# Depois, use "Desconectar e excluir o ambiente de execução" para liberar a GPU.
for name in ("tunnel_process", "api_process", "asr_process", "model_process"):
    stop(name)
print("API, túnel e modelos parados.")
'''


def app_request():
    """Return the exact request FetchJAV sends for TEST_CUES."""
    import llm_translation as llm
    settings = llm.LlmTranslationSettings(
        enabled=True, provider='openai-compatible', model=SERVED_MODEL)
    batch = [{'id': index, 'text': text}
             for index, text in enumerate(TEST_CUES)]
    _headers, payload = llm._request_payload(
        batch, settings, '', 'Japanese', TEST_TARGET)
    return payload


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
    asr_source = (HERE / 'asr_server.py').read_text(encoding='utf-8')
    write_asr = '%%writefile /content/asr_server.py\n' + asr_source
    config = CONFIG % {
        'models': json.dumps(MODELS, ensure_ascii=False),
        'auto_order': AUTO_ORDER,
        'served': SERVED_MODEL,
    }
    self_test = SELF_TEST % {
        'request': json.dumps(app_request(), ensure_ascii=False),
        'cues': list(TEST_CUES),
    }
    sources = [('markdown', INTRO), ('code', config), ('code', INSTALL),
               ('markdown', '### 3. Salvar o código da API\n'
                            'Rode as duas células abaixo.'),
               ('code', write_api), ('code', write_asr), ('code', START_MODEL),
               ('code', START_API), ('code', self_test), ('code', STOP)]
    notebook = {
        'cells': [_cell(kind, source, number)
                  for number, (kind, source) in enumerate(sources)],
        'metadata': {
            'accelerator': 'GPU',
            'colab': {'gpuType': 'L4', 'provenance': []},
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
