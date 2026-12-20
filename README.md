# Rizoma Partilha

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

## Estrutura

```
app.py          aplicação Flask e regras de negócio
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
