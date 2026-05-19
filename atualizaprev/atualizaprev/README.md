# 🚀 AtualizaPrev — Guia de Deploy na VPS

## Estrutura do Projeto

```
atualizaprev/
├── app.py                  ← Aplicação principal Flask
├── requirements.txt        ← Dependências Python
├── gunicorn.conf.py        ← Config do servidor WSGI
├── .env.example            ← Variáveis de ambiente (copie para .env)
├── atualizaprev.service    ← Serviço systemd (para auto-start)
├── nginx.conf              ← Config do Nginx (proxy reverso)
├── static/
│   ├── css/
│   │   ├── main.css        ← Estilos do site público
│   │   └── admin.css       ← Estilos do painel admin
│   ├── js/
│   │   └── main.js         ← Scripts gerais
│   └── img/
│       └── victor.jpg      ← Foto do apresentador (adicione manualmente)
├── templates/
│   ├── base.html           ← Layout base do site
│   ├── index.html          ← Landing page / home
│   ├── posts.html          ← Arquivo de newsletters
│   ├── post_detail.html    ← Página de cada newsletter
│   ├── survey.html         ← Pesquisa de onboarding
│   └── obrigado.html       ← Confirmação de cadastro
│   └── admin/
│       ├── base_admin.html
│       ├── login.html
│       ├── dashboard.html
│       ├── posts.html
│       ├── post_form.html
│       ├── subscribers.html
│       ├── subscriber_detail.html
│       └── change_password.html
└── instance/
    └── atualizaprev.db     ← Banco SQLite (criado automaticamente)
```

---

## Passo a Passo de Deploy

### 1. Enviar arquivos para a VPS

```bash
# Do seu computador:
scp -r ./atualizaprev usuario@IP_DA_VPS:/var/www/
```

Ou clone de um repositório Git:
```bash
# Na VPS:
cd /var/www
git clone https://github.com/seu-usuario/atualizaprev.git
```

### 2. Configurar o ambiente Python

```bash
cd /var/www/atualizaprev

# Criar ambiente virtual
python3 -m venv venv

# Ativar
source venv/bin/activate

# Instalar dependências
pip install -r requirements.txt
```

### 3. Configurar variáveis de ambiente

```bash
cp .env.example .env
nano .env
```

Edite o `.env`:
```
SECRET_KEY=gere-uma-chave-forte-aqui
AC_URL=https://SUACONTA.api-us1.com
AC_KEY=SUA_API_KEY
AC_LIST=1
```

Gerar SECRET_KEY forte:
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### 4. Adicionar foto do Victor

Coloque a foto em:
```
/var/www/atualizaprev/static/img/victor.jpg
```

### 5. Testar localmente na VPS

```bash
source venv/bin/activate
python app.py
```

Acesse: `http://IP_DA_VPS:5111`

Login admin: `http://IP_DA_VPS:5111/admin`
- Usuário: `admin`
- Senha: `admin123`  ← **ALTERE imediatamente!**

### 6. Configurar o serviço systemd (auto-start)

```bash
# Copiar arquivo de serviço
sudo cp /var/www/atualizaprev/atualizaprev.service /etc/systemd/system/

# Recarregar e iniciar
sudo systemctl daemon-reload
sudo systemctl enable atualizaprev
sudo systemctl start atualizaprev

# Verificar status
sudo systemctl status atualizaprev
```

### 7. Configurar Nginx

```bash
# Instalar nginx
sudo apt install nginx -y

# Copiar configuração
sudo cp /var/www/atualizaprev/nginx.conf /etc/nginx/sites-available/atualizaprev

# Editar o domínio
sudo nano /etc/nginx/sites-available/atualizaprev
# Altere: server_name newsletter.seudominio.com.br;

# Ativar o site
sudo ln -s /etc/nginx/sites-available/atualizaprev /etc/nginx/sites-enabled/

# Testar configuração
sudo nginx -t

# Importante: No Nginx está configurada a porta 8111
# Acesse externamente através de http://IP_DA_VPS:8111

# Reiniciar nginx
sudo systemctl restart nginx
```

### 8. Configurar SSL (HTTPS gratuito com Let's Encrypt)

```bash
sudo apt install certbot python3-certbot-nginx -y
sudo certbot --nginx -d newsletter.seudominio.com.br
```

---

## URLs do Sistema

| URL | Descrição |
|-----|-----------|
| `/` | Landing page com formulário de cadastro |
| `/newsletter/<slug>` | Página de cada newsletter |
| `/newsletter/posts` | Arquivo completo de newsletters |
| `/pesquisa?email=X` | Pesquisa de onboarding |
| `/obrigado` | Página de confirmação |
| `/admin` | Dashboard admin |
| `/admin/login` | Login do admin |
| `/admin/posts` | Gerenciar newsletters |
| `/admin/posts/novo` | Criar nova newsletter |
| `/admin/assinantes` | Lista de assinantes |
| `/admin/assinantes/exportar` | Download CSV |

---

## Integração ActiveCampaign

1. Acesse seu painel: `https://suaconta.activehosted.com/settings/developer`
2. Copie a **API URL** e **API Key**
3. Coloque no `.env`:
   ```
   AC_URL=https://suaconta.api-us1.com
   AC_KEY=sua_chave_aqui
   AC_LIST=1  ← ID da lista (veja em Listas)
   ```
4. Reinicie o serviço: `sudo systemctl restart atualizaprev`

Quando um assinante conclui a pesquisa, ele é automaticamente adicionado à lista do ActiveCampaign.

---

## Permissões de Arquivos

```bash
sudo chown -R www-data:www-data /var/www/atualizaprev
sudo chmod -R 755 /var/www/atualizaprev
sudo chmod -R 777 /var/www/atualizaprev/instance   # banco SQLite
sudo chmod -R 777 /var/www/atualizaprev/uploads
```

---

## Fluxo Completo do Usuário

```
1. Usuário acessa /
2. Digita e-mail → POST /cadastrar
3. Redireciona para /pesquisa?email=X
4. Preenche 12 perguntas → POST /pesquisa/salvar
5. Dados salvos no banco + enviados ao ActiveCampaign
6. Redireciona para /obrigado
```

---

## Gerenciamento de Newsletters

**Criar uma newsletter:**
1. Acesse `/admin` → Login
2. Clique em "Nova Newsletter"
3. Escreva o título e conteúdo (editor rico Quill)
4. Adicione URL da imagem de capa
5. Clique em "Publicar Newsletter"
6. O card aparece automaticamente na home e no arquivo!

---

## Backup

```bash
# Backup do banco de dados
cp /var/www/atualizaprev/instance/atualizaprev.db ~/backup_$(date +%Y%m%d).db

# Restaurar
cp ~/backup_20250101.db /var/www/atualizaprev/instance/atualizaprev.db
sudo systemctl restart atualizaprev
```

---

## Suporte

Credenciais padrão do admin:
- **Usuário:** `admin`
- **Senha:** `admin123`

⚠️ **ALTERE a senha no primeiro acesso em:** `/admin/senha`
