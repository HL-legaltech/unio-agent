# Changelog

## 1.6.0

- Num workspace com o GitHub conectado, o agente acompanha cada pull request pelo próprio Unio, em qualquer computador: se está aberto ou já foi mesclado, quais verificações falharam e se a revisão aprovou.
- Para ler os comentários da revisão e o motivo de uma falha, e nos workspaces sem o GitHub conectado, ele continua usando o gh (o programa do GitHub para o terminal).

## 1.5.1

- Na maioria dos sistemas Linux, encerrar uma sessão não espera mais por um disco ocupado: o status da sessão passa pela memória, e o que precisa ficar no disco é gravado em segundo plano.

## 1.5.0

- O agente passa a trabalhar em tarefas e projetos ligados a um cliente como em qualquer outro: comenta, planeja projetos e atualiza o status deles.

## 1.4.1

- As sessões passam a informar, para cada hora, o modelo, o modo rápido, a duração do cache e o número de chamadas, da conversa principal e dos subagentes. Com isso, a página do agente no Unio mostra quanto o uso custaria em preço de API.

## 1.4.0

- No Codex, a sessão sugere unio update quando há versão nova, no macOS, no Linux e no Windows.
- O fim de cada relatório retoma a sessão com unio resume, em qualquer computador.

## 1.3.2

- As sessões do Claude Code aparecem na página do agente no Unio, em qualquer computador (macOS, Linux ou Windows): o que cada uma está fazendo, a tarefa, o uso por hora e, só para você, o comando que a retoma. Pasta e branch nunca saem do computador.
- unio resume DEV-12 retoma a sessão que trabalhou na tarefa, na pasta em que ela começou.
- Precisa do Python 3.9 ou mais novo; sem ele, nenhum status de sessão é enviado e /unio:doctor diz como instalar.

## 1.3.1

- O comando unio cuida do Unio pelo terminal: unio connect, unio status, unio doctor, unio update e unio disconnect. O instalador da página Agente de código o instala.
- /unio:connect mostra unio connect quando o comando está instalado, e /unio:doctor avisa quando ele falta.

## 1.3.0

- O agente move o status de um projeto junto com o trabalho: Em andamento quando uma tarefa começa, Concluído quando todas terminam, e de volta a Em andamento se o trabalho recomeça.
- Um status que uma pessoa escolheu à mão continua como está.

## 1.2.1

- As ferramentas do Unio passam a usar o token do workspace ligado à pasta da sessão. Antes, o Claude Code usava sempre o workspace padrão do computador, mesmo numa pasta de outro workspace.
- No Windows, com o Git for Windows, o aviso de início de sessão, /unio:doctor e a conexão com o Unio funcionam, e a página de aprovação abre sozinha no navegador.
- /unio:doctor confere se a conexão com o Unio vê o workspace desta pasta.

## 1.2.0

- Conecte sem copiar token: /unio:connect mostra um comando que pede a conexão ao Unio. Você confere o código, escolhe o workspace e aprova no navegador, e o token vai direto para este computador.
- O instalador faz o mesmo quando você o roda sem --workspace, ou com --browser.

## 1.1.0

- Um comando só instala o plugin e guarda o token: copie-o da página Configurações > Pessoal > Agente de código, no Unio.
- Cada workspace guarda o próprio token. O primeiro vale em todas as pastas; outro vale só na pasta onde você rodou o comando, a menos que você escolha o computador todo.
- /unio:connect leva a essa página e, quando a pasta já tem workspace, mostra o comando que troca o token.

## 1.0.0

- Primeira versão: a skill do Unio (1.0), o servidor MCP do Unio e os comandos /unio:connect, /unio:doctor, /unio:update e /unio:help.
- /unio:connect mostra como salvar o token num terminal seu, sem que ele passe pelo chat.
- No início da sessão, um aviso diz quando o Unio não está conectado, quando o token foi recusado ou está para vencer, e quando sai uma versão nova.
