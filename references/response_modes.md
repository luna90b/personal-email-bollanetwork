# Templates de Resposta — V1.1

## 4 Templates Padrão

### 1. Suporte (`suporte`)
**Tom:** Profissional, empático, resolve problemas
**Estrutura:** Saudação → Reconhecimento → Solução → Ajuda extra → Despedida
**Exemplo:** "Olá João, obrigado por entrar em contato! Vi que você está com dificuldade no acesso. Tente limpar o cache do navegador e acessar novamente. Se não resolver, me avisa que busco outra solução! Abraço!"

### 2. Business (`business`)
**Tom:** Profissional caloroso, focado em oportunidades
**Estrutura:** Saudação → Contexto → Proposta de valor → Próximos passos
**Exemplo:** "Olá Carlos, bom dia! Agradeço o interesse. O plano Pro seria ideal para vocês. Posso preparar uma proposta personalizada?"

### 3. Casual (`casual`)
**Tom:** Informal, como amigo respondendo
**Estrutura:** Saudação descontraída → Resposta direta → Despedida simples
**Exemplo:** "E aí Pedro! Sobre o projeto, pode deixar que eu vejo isso amanhã. Qualquer coisa, é só chamar!"

### 4. Formal (`formal`) ⭐ PADRÃO
**Tom:** Corporativo rigoroso, sem informalidade
**Estrutura:** Prezado(a) → Acusar recebimento → Conteúdo → Atenciosamente
**Exemplo:** "Prezado Sr. Silva, acusamos o recebimento de sua correspondência. A documentação será encaminhada ao setor competente. Atenciosamente,"

## Criar Novos Templates

Todo template novo segue esta estrutura interna:
- `name` — identificador único (lowercase, sem espaços)
- `display_name` — nome bonito para exibição
- `tone` — descrição detalhada do tom de voz
- `format_template` — estrutura: Etapa1 → Etapa2 → Etapa3
- `greeting` — saudação com `{nome}` para personalizar
- `farewell` — despedida padrão
- `examples` — 2 exemplos de respostas completas

Isso garante que TODOS os templates sigam um padrão de qualidade.

**Comando:** `email_manager.py --action create-mode --name "parceiro" --description "Tom colaborativo, de igual para igual"`

## Adaptar Templates

O Boss pode pedir ajustes:
- "Responde mais curto" → Atualiza preferences
- "Use menos emojis" → Ajusta template ativo
- "Assine como BollaNetwork" → Atualiza farewell
