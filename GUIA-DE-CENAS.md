# Guia do cenas.yaml

Para pedir uma história nova em outra conversa, envie este arquivo junto com o pedido.

## Estrutura
```yaml
titulo: Nome da história
voz: pt-BR-AntonioNeural      # pt-BR-FranciscaNeural | nenhuma
ritmo: "+0%"                  # "-10%" mais lento, "+10%" mais rápido
novos_personagens: {}         # opcional
cenas:
  - cenario: velho_oeste
    clima: entardecer
    narracao: Texto falado nesta cena.
    duracao: 4                # opcional: duração mínima em segundos
    personagens: []
    elementos: []
```
A duração da cena acompanha a narração. Ideal: 1 ou 2 frases por cena (3 a 8 s).

## Opções
- **cenario:** velho_oeste, acampamento, silhueta, sala, escritorio, rua, jantar, palco, telhado, liso
- **clima:** entardecer, noite, dia, dourado
- **extras da cena:** `placas: [HOTEL, SALOON, BANCO, XERIFE]` (velho_oeste), `cavaleiros: 3`, `zoom: [1.0, 1.15]`

## Personagens
`{quem: ruth, id: ruth, x: 960, escala: 1.25, pose: parado, expressao: neutro, virado: false}`

- **quem:** you, mom, dad, boss, rich, hero, friend1, friend2, boone, ruth, pip, sheriff, kid, worker (ou um novo)
- **x:** 0 a 1920. Deixe pelo menos 350 entre personagens.
- **pose:** parado, cintura, bracos_cruzados, apontando, duvida, pensando, acenando, bracos_para_cima, triste, segurando, apresentando
- **expressao:** neutro, feliz, preocupado, bravo, esperto, pensativo, triste, surpreso
- **mudanças:** `gestos: [["40%", acenando]]`, `expressoes: [["60%", feliz]]`, `falando: [[0.5, 2.0]]`

### Criar personagem
```yaml
novos_personagens:
  lia:
    base: ruth
    pele: c                    # a, b, c, d, e
    cabelo: cacheado           # curto, longo, cacheado, coque, careca, penteado
    cor_cabelo: "#2b1f1a"
    camisa: "#e2d6bc"
    casaco: "#6a4a2c"          # false remove
```
Outros campos: calca, sapato, chapeu, faixa, lenco, gravata, bigode, barba, oculos, coldre, estrela, vestido, feminino, crianca, gordo.
Use só personagens originais (nada de jogos, filmes ou TV).

## Elementos
`em` é quando aparece: segundos (`2`) ou porcentagem da cena (`"40%"`). `ate` é quando some.

| tipo | campos | opcionais |
|---|---|---|
| nome | titulo, x, y | sub |
| carimbo | texto, x, y | |
| balao | texto, quem | ate, pensamento, x, y |
| legenda | texto | ate, y |
| titulo | texto, x, y | ate, tamanho |
| icone | icone, x, y | ate, tamanho |
| contador | para, x, y | de, prefixo |
| cartao | titulo, linhas, x, y | ate |
| estrelas | titulo, x, y | nota (0 a 5) |

**icone:** dinheiro, saco, casa, coracao, escudo, relogio, trofeu, balanca, pergunta, conta, alerta, celular, maleta, engrenagem, livro, cadeado, acordo

## Formato vertical (Shorts, Reels)
`formato: 9x16` no topo (padrão: `16x9`). A tela passa a ser 1080x1920, com pés em y=1500, escala 1.6 e cabeça perto de y=750. Use x entre 200 e 880 e deixe o rodapé (abaixo de y=1700) livre.

## Lago e pesca
- **cenario:** `lago` (água) ou `praia` (areia e água)
- **barcos:** `[{x: 540, y: 1520, escala: 1.0}]`, desenhados na frente dos personagens (`atras: true` desenha ao fundo)
- **rede:** `{x: 540, y: 1540, peixes: 40}` (0 = rede vazia)
- **figurino:** `tunica: true`, `barba_cheia: true`

No formato 16x9 a tela tem 1920x1080. Não cubra a cabeça dos personagens (com escala 1.25 ela fica perto de y=450).

## Áudio próprio
- Voz gravada: `historias/<nome>/audio/01.mp3`, `02.mp3`... (um por cena). Substitui a voz automática.
- Música: `historias/<nome>/musica.mp3`.
