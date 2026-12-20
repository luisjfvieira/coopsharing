# coopsharing — Rizoma Partilha

Protótipo de uma plataforma de aluguer de bens entre cooperantes da Rizoma Cooperativa Integral, inspirada no Rnters.

Um cooperante disponibiliza um bem seu (uma bicicleta de carga, uma ferramenta, uma tenda…) e outro cooperante aluga-o. De cada aluguer, uma parte vai para a cooperativa e o resto para o cooperante proprietário.

> **Versão de teste.** Não há pagamentos reais: os valores são lançados numa conta corrente interna de cada membro e da cooperativa.

## Como funciona a repartição

- A **administração** define, para cada categoria, uma **taxa mínima** para a cooperativa (por defeito 8%).
- Quem **disponibiliza** o bem escolhe a percentagem para a cooperativa: nunca abaixo do mínimo da categoria, e pode ir **até 100%**.
- A taxa fica fixada no momento do pedido. Se a administração subir um mínimo, os pedidos novos usam o valor novo; os pedidos já feitos não mudam.
- O arredondamento é feito à parte da cooperativa (ao cêntimo); o proprietário recebe o restante, por isso a soma bate sempre certo com o total.

## Fluxo de um aluguer

1. O membro escolhe as datas e envia um pedido (estado **pendente**). Vê logo quanto vai para o proprietário e quanto para a cooperativa.
2. O proprietário **aceita** ou **recusa**. Não são aceites pedidos que se cruzem com datas já pendentes ou aceites.
3. Quando o bem é devolvido, o proprietário marca a reserva como **concluída**. Nesse momento são lançados três movimentos na conta corrente:
   - quem alugou: −total
   - proprietário: +a sua parte
   - cooperativa: +a sua parte
4. Pedidos pendentes ou aceites podem ser **cancelados** por qualquer uma das partes.

## Pôr a correr

Precisa de Python 3.10 ou mais recente.

```bash
python -m venv .venv
source .venv/bin/activate        # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed.py                   # cria dados de demonstração
flask --app app run              # abre http://127.0.0.1:5000
```

Contas de demonstração criadas pelo `seed.py` (palavra-passe `partilha123`):

| Email | Papel |
|---|---|
| ana@exemplo.org | administração |
| bruno@exemplo.org | membro com bens |
| carla@exemplo.org | membro com bens |

Testes:

```bash
pip install pytest
python -m pytest
```

## Publicar online

O GitHub Pages só serve páginas estáticas, por isso não corre esta aplicação. Há três formas de a pôr online, consoante o objetivo:

| Opção | Para quê | Dados guardados? | Custo |
|---|---|---|---|
| GitHub Codespaces | Experimentar ou mostrar numa reunião | Enquanto o codespace existir | Quota gratuita mensal |
| Render | Link público para mostrar a outras pessoas | **Não**: volta aos dados de demonstração quando adormece | Grátis |
| PythonAnywhere | Piloto com membros reais | **Sim** | Grátis (renovar a app 1 vez por mês) |

### GitHub Codespaces (o mais rápido)

1. Na página do repositório: botão verde **Code** → separador **Codespaces** → **Create codespace on main**.
2. Espera 1–2 minutos. A plataforma arranca sozinha com os dados de demonstração e abre num separador novo.
3. Para mostrar a outra pessoa: separador **Ports** → botão direito na porta 5000 → **Port visibility → Public**, e partilha o link.
4. O codespace desliga-se quando fica parado. Para voltar, abre-o outra vez em **Code → Codespaces**.

### Render (link público de demonstração)

1. Cria conta em https://render.com e liga-a ao GitHub, dando acesso ao repositório `coopsharing`.
2. **New → Blueprint** → escolhe `coopsharing`. O ficheiro `render.yaml` já tem tudo configurado.
3. Ao fim de uns minutos tens um link `https://coopsharing-xxxx.onrender.com`.

No plano gratuito, o serviço adormece ao fim de 15 minutos sem visitas e demora cerca de um minuto a acordar. Sempre que isso acontece, a base de dados volta ao estado de demonstração.

### PythonAnywhere (dados permanentes)

1. Cria uma conta gratuita ("Beginner") em https://www.pythonanywhere.com
2. Põe o código lá. Como o repositório é privado, a forma mais simples é descarregar o zip do GitHub (**Code → Download ZIP**), carregá-lo no separador **Files** e, numa consola **Bash**, correr:
   ```bash
   unzip coopsharing-main.zip && mv coopsharing-main coopsharing
   cd coopsharing && pip install --user -r requirements.txt && python seed.py
   ```
   (`seed.py` cria os dados de demonstração. Se quiseres começar vazio, salta este passo e cria a primeira conta de administração como explicado abaixo.)
3. Separador **Web** → **Add a new web app** → **Manual configuration** → Python 3.12 (ou a mais recente).
4. Na mesma página, abre o ficheiro **WSGI configuration file**, apaga o conteúdo e põe (troca `UTILIZADOR` e inventa uma chave longa e aleatória):
   ```python
   import os, sys
   sys.path.insert(0, "/home/UTILIZADOR/coopsharing")
   os.environ["SECRET_KEY"] = "uma-frase-longa-e-aleatoria-so-tua"
   from wsgi import app as application
   ```
5. Carrega em **Reload**. A plataforma fica em `https://UTILIZADOR.pythonanywhere.com`.
6. No plano gratuito, a app tem de ser renovada uma vez por mês com o botão **Run until 1 month from today** no separador Web.

### Tornar uma conta administradora

Depois de criares a tua conta na plataforma, numa consola na pasta do projeto:

```bash
python -c "import sqlite3; db=sqlite3.connect('rizoma_partilha.db'); db.execute(\"UPDATE membros SET is_admin=1 WHERE email='o-teu@email.pt'\"); db.commit()"
```

## Estrutura

```
app.py          aplicação Flask e regras de negócio
wsgi.py         ponto de entrada para servidores (gunicorn, PythonAnywhere)
render.yaml     configuração para o Render
.devcontainer/  configuração para o GitHub Codespaces
schema.sql      tabelas: membros, bens, reservas, movimentos, categorias
seed.py         dados de demonstração
templates/      páginas (Jinja)
static/         estilos
tests/          testes automáticos
```

## Antes de usar a sério

- Definir `SECRET_KEY` com um valor aleatório e secreto (variável de ambiente).
- Correr atrás de um servidor próprio (ex.: gunicorn + nginx) e não com `flask run`.
- Ligar a contas de membro reais (ou ao sistema de gestão de membros da Rizoma) em vez de registo aberto.
- Decidir como a conta corrente se liga à faturação e contabilidade, incluindo o IVA.
- Ver seguros, caução e regras para danos ou atrasos na devolução.

## Ideias para próximas versões

- Fotos carregadas diretamente (em vez de link).
- Caução por bem e registo de danos.
- Notificações por email para pedidos e respostas.
- Avaliações depois de cada aluguer.
- Calendário visual de disponibilidade.
- Códigos para caixas de chaves (carros, bicicletas).
