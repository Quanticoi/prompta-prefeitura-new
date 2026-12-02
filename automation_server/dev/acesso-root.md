# Como entrar no Prompta como root

O root cadastra administradores, cria papéis e define a quais diários cada pessoa tem acesso.

## Primeiro acesso

**No seu computador (Windows).** Com a homologação local rodando, execute este comando no PowerShell, na raiz do projeto. Ele abre a ativação no navegador para `rui.lima@fsbholding.com.br`.

```powershell
.\automation_server\dev\primeiro-acesso-local.cmd
```

**Na AWS.** Depois que o pipeline rodar, abra o **AWS Secrets Manager**, selecione o segredo de ativação do Prompta, clique em **Recuperar valor do segredo** e abra o link do campo `activation_url`. A configuração do primeiro deploy está no fim desta página.

**Na tela de ativação**, os passos são iguais nos dois ambientes:

1. Confira o e-mail, informe seu nome e escolha uma senha de pelo menos 12 caracteres.
2. No celular, abra o **Google Authenticator**, toque em **+**, escolha ler um QR Code e aponte a câmera para o código na tela. A conta aparecerá como **Prompta**. Funciona mesmo com o painel em `localhost`.
3. Digite no painel o código de seis dígitos que apareceu no aplicativo e clique em **Ativar e entrar**.

O link vale por 20 minutos. Se expirar, execute novamente o comando local ou a etapa de migração do pipeline para obter outro.

## Já ativei. Como entro e cadastro a equipe?

Abra o painel e clique em **Entrar na plataforma**. Use o e-mail da ativação, a senha que você criou e o código atual do autenticador. Na homologação, abra o [login local](http://localhost:18092/login).

| O que você quer fazer | Onde fazer |
| --- | --- |
| Cadastrar um administrador | **Administração → Usuários → Novo usuário**. Preencha os dados, escolha o papel `admin`, selecione os diários e salve. |
| Cadastrar um leitor ou atribuir outro papel | **Administração → Usuários → Novo usuário**. Escolha `leitor` ou um papel já criado e selecione os diários. |
| Criar um papel | **Administração → Papéis → Novo papel**. Escolha as permissões e salve. O papel passa a aparecer no cadastro de usuários. |

## Configurar o pipeline da AWS uma vez

1. Crie um segredo exclusivo no **AWS Secrets Manager**, por exemplo `prompta/producao/ativacao-root`, com valor inicial `{}`. Copie o ARN completo. Dê ao job de migração a permissão `secretsmanager:PutSecretValue` nesse segredo e ao responsável pelo root a permissão `secretsmanager:GetSecretValue`. Se usar chave KMS própria, autorize a gravação e a leitura na chave também.
2. No job de migração, configure `PRODUCT_ROOT_EMAIL` com o e-mail do root, `PRODUCT_PUBLIC_URL` com o endereço HTTPS do painel e `PRODUCT_ROOT_SECRET_ARN` com o ARN copiado.
3. Na imagem do produto, com acesso ao banco da instalação, execute `python -m prompta migrate`. O job grava o link de ativação no segredo. Depois que o root ativa a conta, os próximos deploys preservam o acesso.
