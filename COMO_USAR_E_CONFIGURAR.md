# LoRaDash - Uso e Configuracao

## Estrutura minima

Os arquivos essenciais do projeto sao:

- `app/`
- `.env.example`
- `run.py`
- `requirements.txt`
- `ABRIR_DASHBOARD.bat`
- `firmware/`
- `COMO_USAR_E_CONFIGURAR.md`

## Instalar

Instale o Python 3.11 ou superior e rode:

```powershell
pip install -r requirements.txt
```

## Abrir com um clique

No Windows, execute:

- `ABRIR_DASHBOARD.bat`

Ele verifica se o servidor ja esta ativo, inicia em segundo plano se necessario e abre o navegador.

## Acesso padrao

- URL: `http://127.0.0.1:8000`
- Usuario: `admin`
- Senha: `lora1234`

## Configuracao

Copie `.env.example` para `.env` e edite na raiz.

Exemplo:

```env
DASH_USER=admin
DASH_PASSWORD=change-me
DB_PATH=leituras.db
SERIAL_BAUD=115200
SERIAL_PORT=COM4
SERIAL_SCAN_INTERVAL=3
HOST=0.0.0.0
PORT=8000
OPEN_BROWSER=0
```

## Campos do `.env`

- `DASH_USER`: usuario do painel
- `DASH_PASSWORD`: senha do painel
- `DB_PATH`: banco SQLite
- `SERIAL_BAUD`: velocidade serial
- `SERIAL_PORT`: porta fixa, como `COM4`
- `SERIAL_SCAN_INTERVAL`: intervalo de reconexao serial
- `HOST`: interface de rede
- `PORT`: porta HTTP
- `OPEN_BROWSER`: abre navegador ao iniciar por `python run.py`

## Fluxo rapido para a apresentacao

1. Conecte o dispositivo.
2. Confirme `SERIAL_PORT` no `.env`.
3. Clique em `ABRIR_DASHBOARD.bat`.
4. Faca login no painel.
5. Verifique o status serial no rodape lateral.

## Firmware

Os firmwares de transmissao e recepcao ficam em `firmware/`.

O arquivo `loraDashboard.c` foi publicado com placeholders para rede e token:

- `REPLACE_WITH_WIFI_SSID`
- `REPLACE_WITH_WIFI_PASSWORD`
- `REPLACE_WITH_SERVER_IP`
- `REPLACE_WITH_SHARED_TOKEN`

## Se algo falhar

- Navegador nao abriu: acesse `http://127.0.0.1:8000`
- Login falhou: confira `DASH_USER` e `DASH_PASSWORD` no seu `.env`
- Serial nao conectou: revise `SERIAL_PORT`
- App nao iniciou: rode `python run.py` para ver o erro tecnico
