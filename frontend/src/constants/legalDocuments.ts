export type LegalSection = {
  title: string;
  paragraphs?: string[];
  items?: string[];
};

export type LegalDocumentKey = "privacidade" | "termos-de-uso";

export type LegalDocumentContent = {
  eyebrow: string;
  title: string;
  summary: string;
  sections: LegalSection[];
};

export const LEGAL_DOCUMENTS: Record<LegalDocumentKey, LegalDocumentContent> = {
  privacidade: {
    eyebrow: "01 / 02 · PRIVACIDADE",
    title: "Política de Privacidade",
    summary:
      "Este documento explica quais informações o WePay utiliza para organizar despesas pessoais e compartilhadas e como alguns recursos funcionam.",
    sections: [
      {
        title: "Aplicativo e escopo",
        paragraphs: [
          "O WePay oferece recursos para registrar despesas pessoais e organizar despesas em grupo. Esta política descreve o tratamento de dados relacionado a esses recursos.",
          "Este projeto é um trabalho acadêmico de conclusão de curso (TCC).",
        ],
      },
      {
        title: "Dados utilizados e finalidades",
        paragraphs: [
          "Para criar e manter uma conta, o aplicativo utiliza nome, e-mail e senha. A senha é armazenada em formato de hash no backend. O perfil pode incluir, se a pessoa optar por informar, telefone, avatar e chave Pix.",
          "Para disponibilizar os recursos, também são utilizados dados de sessão, preferências, despesas pessoais e compartilhadas, categorias, grupos, participantes e convites, divisões, pagamentos e saldos.",
          "Avatares podem ser enviados nos formatos JPEG, PNG ou WEBP, com limite de 1,5 MB.",
        ],
      },
      {
        title: "Despesas e informações financeiras",
        paragraphs: [
          "As informações sobre despesas, pagamentos, divisões e saldos são usadas para mostrar registros pessoais e os grupos dos quais a pessoa participa. Informações inseridas em espaços compartilhados podem ficar visíveis aos demais participantes.",
          "A chave Pix é um campo opcional do perfil. O aplicativo organiza registros de despesas; esta descrição não significa que o WePay execute ou intermedeie pagamentos.",
        ],
      },
      {
        title: "Leitura de recibos e Google Gemini",
        paragraphs: [
          "Quando a pessoa usa o leitor de recibos, a imagem enviada ao backend é processada em memória para solicitar ao Google Gemini sugestões de estabelecimento, data, valor total, moeda e categoria. A imagem não é persistida pelo backend como arquivo próprio.",
          "A pessoa revisa o resultado antes de salvar a despesa. O WePay não define nesta política prazos de retenção ou região de processamento do Google Gemini.",
        ],
      },
      {
        title: "Autenticação e armazenamento no dispositivo",
        paragraphs: [
          "No cliente web, o access token fica em memória e o backend envia o refresh token em cookie HttpOnly. Nos aplicativos nativos, os tokens usam o armazenamento seguro do sistema. As preferências são armazenadas em AsyncStorage.",
          "Nas versões nativas, o aplicativo pode solicitar permissão para notificações push. Se esse recurso estiver ativado, um token do dispositivo poderá ser tratado para a entrega das notificações.",
        ],
      },
      {
        title: "Recuperação de senha e serviços Google",
        paragraphs: [
          "Atualmente, o Resend envia os e-mails de recuperação de senha. SMTP é uma alternativa implementada no código. O link expira em 30 minutos e só pode ser usado uma vez.",
          "A versão de produção não acessa conteúdo de caixas postais Gmail. A Gmail API foi testada, mas ainda não está integrada à produção. O Google Gemini é utilizado separadamente para sugestões a partir de recibos.",
          "Se uma API Google que disponibilize dados de usuário for integrada futuramente, esses dados e os dados derivados serão usados apenas para fornecer ou aprimorar funcionalidades visíveis e solicitadas pela pessoa usuária; não serão vendidos nem usados para publicidade. O compartilhamento ocorrerá somente nas hipóteses permitidas pela Política de Dados de Usuários das APIs do Google e pelos requisitos de Uso Limitado. O acesso humano será restrito às exceções permitidas por essa política, como consentimento afirmativo para dados específicos, investigação de segurança ou abuso, ou obrigação legal. Esta condição não significa que a integração Gmail esteja ativa nem que exista certificação do Google.",
        ],
      },
      {
        title: "Compartilhamento e infraestrutura",
        paragraphs: [
          "Dados inseridos em grupos podem ser compartilhados com seus participantes para consultar e organizar despesas. A imagem do recibo é processada em memória pelo backend e enviada ao Google Gemini para a análise solicitada.",
          "O frontend é hospedado no GitHub Pages. O backend Python/Flask, o MySQL e o Redis estão em Railway.",
          "Na recuperação de senha, o endereço de destino e a mensagem são processados pelo Resend em produção ou pelo SMTP configurado como alternativa no código.",
        ],
      },
      {
        title: "Retenção e exclusão da conta",
        paragraphs: [
          "A exclusão exige a senha atual e é rejeitada enquanto a conta tiver saldo negativo. São excluídos gastos pessoais, registros de uso do Gemini, notificações, tokens push, tokens de atualização e recuperação, convites associados à conta e categorias.",
          "Campos pessoais são anonimizados ou apagados, as credenciais são invalidadas e a conta é marcada como excluída. O histórico compartilhado, as descrições e as observações de grupos podem permanecer sob uma identidade anonimizada. Grupos vazios podem ser removidos e a administração pode ser transferida.",
          "O WePay ainda não formalizou prazos específicos de retenção para recibos, logs, backups ou dados mantidos por provedores externos.",
        ],
      },
      {
        title: "Cookies e preferências",
        paragraphs: [
          "O cookie HttpOnly do refresh token é usado no cliente web para a sessão. O access token web fica em memória; nos aplicativos nativos, os tokens ficam no armazenamento seguro. Preferências são guardadas em AsyncStorage.",
          "Esta política não afirma que não existam logs técnicos ou outros registros operacionais.",
        ],
      },
      {
        title: "Direitos e contato",
        paragraphs: [
          "A LGPD prevê direitos relacionados a dados pessoais que, nos termos da lei aplicável, podem incluir confirmação de tratamento, acesso, correção, portabilidade, informação sobre compartilhamento, anonimização, bloqueio e eliminação.",
          "Para dúvidas sobre privacidade e LGPD, use o e-mail wepayfinanceapp@gmail.com. Não foi nomeado um encarregado formal de dados.",
          "Esta página é informativa e não constitui aconselhamento jurídico.",
        ],
      },
    ],
  },
  "termos-de-uso": {
    eyebrow: "02 / 02 · USO",
    title: "Termos de Uso",
    summary:
      "Estes termos apresentam as condições gerais para usar os recursos do WePay de registro de despesas pessoais e organização de despesas em grupo.",
    sections: [
      {
        title: "Finalidade e limites do serviço",
        paragraphs: [
          "O WePay disponibiliza recursos para registrar despesas pessoais e organizar despesas, divisões, pagamentos e saldos em grupos. As informações exibidas dependem dos dados inseridos pelas pessoas participantes.",
          "O aplicativo organiza registros informados pelas pessoas; não movimenta valores nem confirma que um pagamento tenha ocorrido.",
        ],
      },
      {
        title: "Cadastro e conta",
        paragraphs: [
          "O cadastro usa nome, e-mail e senha. A pessoa deve fornecer informações corretas e manter seus dados de acesso sob controle. Não é necessário confirmar o e-mail para entrar na conta.",
        ],
      },
      {
        title: "Responsabilidades da pessoa usuária",
        items: [
          "Usar o aplicativo de acordo com a legislação aplicável e estes termos.",
          "Manter a senha e os meios de acesso sob controle e avisar pelo canal de contato se notar uso não reconhecido.",
          "Conferir os dados inseridos e verificar se podem ser incluídos no grupo escolhido.",
          "Respeitar a privacidade e os direitos das demais pessoas participantes.",
        ],
      },
      {
        title: "Despesas pessoais e compartilhadas",
        paragraphs:[
          "Registros pessoais são organizados para a conta que os criou. Despesas, divisões, pagamentos, saldos e outras informações adicionadas a grupos podem ser vistas pelos participantes.",
          "O aplicativo não realiza transferências de dinheiro entre participantes. As pessoas devem conferir os registros e combinar pagamentos fora do aplicativo.",
        ],
      },
      {
        title: "Leitura assistida por inteligência artificial",
        paragraphs: [
          "A leitura de recibos pode enviar a imagem ao backend para solicitar ao Google Gemini sugestões de estabelecimento, data, valor total, moeda e categoria. A imagem é processada em memória e não é persistida pelo backend como arquivo próprio.",
          "O resultado é uma sugestão e pode estar incompleto ou incorreto. A pessoa deve revisá-lo antes de salvar.",
        ],
      },
      {
        title: "Uso aceitável",
        paragraphs: [
          "Não use o aplicativo para atividades ilícitas, para prejudicar outras pessoas, tentar acessar contas ou sistemas sem autorização ou interferir no funcionamento do serviço.",
          "Não insira em grupos informações que não tenha autorização para compartilhar.",
        ],
      },
      {
        title: "Disponibilidade e manutenção",
        paragraphs: [
          "Recursos podem sofrer alterações ou interrupções por manutenção, atualizações ou situações técnicas. Não há garantia de disponibilidade ininterrupta.",
        ],
      },
      {
        title: "Encerramento e exclusão",
        paragraphs: [
          "A exclusão exige a senha atual e é rejeitada enquanto houver saldo negativo. Dados pessoais e despesas pessoais são removidos; histórico, descrições e observações compartilhadas podem permanecer sob identidade anonimizada.",
          "Grupos vazios podem ser removidos e a administração pode ser transferida.",
        ],
      },
      {
        title: "Responsabilidade",
        paragraphs: [
          "Cada pessoa é responsável por conferir os dados que registra e pelas decisões tomadas com base neles. O serviço é oferecido conforme sua disponibilidade e não garante que registros ou sugestões automatizadas estejam corretos.",
          "Nada neste documento exclui direitos ou responsabilidades que não possam ser afastados pela legislação brasileira aplicável, incluindo a LGPD.",
        ],
      },
      {
        title: "Contato",
        paragraphs: [
          "Dúvidas sobre estes termos ou sobre o uso do aplicativo podem ser enviadas para wepayfinanceapp@gmail.com.",
          "Este documento é informativo e não constitui aconselhamento jurídico.",
        ],
      },
    ],
  },
};
