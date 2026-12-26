# Lâmpada

App web (PWA) para ler a Bíblia em 6 ou 12 meses.

## Rodar no computador
    pip install -r requirements.txt
    python app.py
Abra http://127.0.0.1:5000. Sem variáveis do Turso, os dados ficam em `lampada.db`.

## Publicar (Turso + Render)
1. No Turso, crie um banco e um token. As tabelas são criadas sozinhas.
2. Envie esta pasta para um repositório no GitHub.
3. No Render, use **New > Blueprint** e aponte para o repositório.
4. Informe `TURSO_DATABASE_URL` e `TURSO_AUTH_TOKEN`.
   Sem a URL do Turso o app usa um arquivo local, que o Render apaga a cada publicação.
5. No plano gratuito do Render o serviço hiberna e o primeiro acesso demora.

## Evitar a hibernação (UptimeRobot)
Crie um monitor HTTP(s) para `https://SEU-APP.onrender.com/saude`, a cada 5 minutos.
As 750 horas gratuitas do Render são divididas entre todos os serviços gratuitos do mesmo workspace.

## Instalar no celular
Android (Chrome): menu > Adicionar à tela inicial. iPhone (Safari): Compartilhar > Adicionar à Tela de Início.

## Esqueci o PIN
    python redefinir_pin.py 61999998888 4321
com as variáveis do Turso definidas no terminal.

## Testes
    pip install pytest && python -m pytest -q
