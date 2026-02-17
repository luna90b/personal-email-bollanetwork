# Modelos de Resposta — Documentação Completa

## Índice
1. [Modelos Pré-definidos](#modelos-pre-definidos)
2. [Como Criar Novos Modelos](#como-criar-novos-modelos)
3. [Sistema de Templates](#sistema-de-templates)
4. [Aprendizado Adaptativo](#aprendizado-adaptativo)

---

## Modelos Pré-definidos

### 1. Suporte Técnico (`suporte`)
- **Tom:** Profissional, empático, orientado a solução
- **Quando usar:** Clientes com problemas técnicos, dúvidas sobre produtos/serviços
- **Estrutura:** Saudação → Reconhecimento → Solução → Despedida
- **Assinatura:** Equipe de Suporte

### 2. Comercial/Vendas (`vendas`)
- **Tom:** Entusiasmado, persuasivo, focado em valor
- **Quando usar:** Leads, propostas comerciais, follow-ups de venda
- **Estrutura:** Saudação calorosa → Benefícios → CTA → Disponibilidade
- **Assinatura:** Equipe Comercial

### 3. Corporativo/Formal (`profissional`)
- **Tom:** Formal, direto, respeitoso
- **Quando usar:** Comunicações institucionais, parceiros, fornecedores
- **Estrutura:** Prezado(a) → Conteúdo → Próximos passos → Atenciosamente
- **Assinatura:** Atenciosamente

### 4. Pessoal/Amigável (`casual`)
- **Tom:** Informal, amigável, descontraído
- **Quando usar:** Colegas, amigos, contatos pessoais
- **Estrutura:** Saudação informal → Resposta direta → Despedida simples
- **Assinatura:** (nome apenas)

### 5. Assistente Pessoal (`assistente`)
- **Tom:** Eficiente, organizado, prestativo
- **Quando usar:** Agendamentos, organização, confirmações
- **Estrutura:** Confirmação → Itens organizados → Ações → Disponibilidade
- **Assinatura:** Assistente de [Nome]

---

## Como Criar Novos Modelos

### Via Comando:
```bash
python3 scripts/email_manager.py --action create-mode \
    --name "parceiro" \
    --description "Tom colaborativo e de igualdade. Para comunicação com parceiros de negócio."
```

### Padrão para Criação via AI:
Ao criar um novo modelo, a AI usa o seguinte template padrão:

```json
{
    "name": "identificador_lowercase",
    "display_name": "Nome de Exibição",
    "tone": "Descrição detalhada do tom de voz",
    "format_template": "Estrutura: Etapa1 → Etapa2 → Etapa3",
    "greeting": "Saudação padrão com {nome}",
    "farewell": "Despedida padrão",
    "examples": "2-3 exemplos de respostas completas",
    "is_custom": true
}
```

### Sugestões de Modelos Adicionais:
- `onboarding` — Para novos clientes/funcionários
- `cobranca` — Para cobranças educadas
- `feedback` — Para solicitar/dar feedback
- `newsletter` — Para comunicações em massa
- `emergencia` — Para situações urgentes

---

## Aprendizado Adaptativo

O chefe pode ajustar o comportamento enviando instruções por email:

**Exemplo de ajustes:**
- "Responda mais curto" → Reduz tamanho das respostas
- "Use mais emojis" → Adiciona emojis ao template
- "Assine como BollaNetwork Team" → Atualiza assinatura
- "Nunca diga 'infelizmente'" → Adiciona restrição

Ajustes são salvos em `user_preferences` e `learning_history` para rastreabilidade.
