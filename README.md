# Animação cutout com GitHub Actions

Você edita `historias/<nome>/cenas.yaml` e o GitHub renderiza um MP4 horizontal (1920x1080) ou vertical (1080x1920) com narração e efeitos sonoros.

## Primeira vez
1. Crie um repositório no GitHub.
2. Envie **o conteúdo** desta pasta para a raiz dele.
3. Confira se `.github/workflows/render.yml` subiu. Pastas começadas com ponto ficam ocultas em alguns computadores; se faltar, use *Add file > Create new file*, digite esse caminho e cole o conteúdo.
4. Abra a aba **Actions**, escolha **Renderizar vídeo**, clique em **Run workflow**.
5. Ao terminar, baixe o arquivo em **Artifacts** (vídeo e folha de conferência).

## Nova história
Crie `historias/minha-historia/cenas.yaml` e faça o commit. O push já dispara a renderização em qualidade final.
Para uma prévia rápida, use *Run workflow* com qualidade `previa`.

Veja todas as opções em [GUIA-DE-CENAS.md](GUIA-DE-CENAS.md).

## Rodar no computador (opcional)
Precisa de Python, ffmpeg, cairo e a fonte Poppins (pasta `fonts/`).
```
pip install -r requirements.txt
python render.py exemplo --contato
```

## Observações
- A voz automática usa o `edge-tts`, um serviço online gratuito e não oficial. Se ele parar, coloque seus áudios na pasta `audio/`.
- Repositórios privados gastam os minutos de Actions da sua conta.
- O motor de desenho vem do pacote GrowKaz Cutout Tales (licença MIT, em `LICENSE.txt`). Fonte Poppins: SIL Open Font License.
