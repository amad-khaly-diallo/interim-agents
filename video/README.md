# Vidéo de démo (Remotion)

Vidéo explicative en motion design, 1 min 17, 1920×1080, voix off française (Google, via `gTTS`).
Mise en scène du fonctionnement à partir des données de démo fictives, pas un enregistrement d'écran.

```bash
npm install
npx remotion studio                                   # aperçu
uv run --no-project --with gTTS python -I scripts/voiceover.py public/vo   # régénérer les voix
npx remotion render InterimAgentsDemo out/interim-agents-demo.mp4         # rendu MP4
```

- Scènes : `src/scenes.tsx` ; enchaînement, durées et voix : `src/Video.tsx` ; style : `src/theme.tsx`.
- Si une phrase change, vérifier sa durée (le script l'affiche) et allonger la scène dans `src/Video.tsx`
  et le total dans `src/Root.tsx`.
