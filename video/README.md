# Vidéo de démo (Remotion)

Motion design, 1 min 12, 1920×1080, sans voix. Mise en scène du fonctionnement à partir des données de démo
fictives, pas un enregistrement d'écran.

```bash
npm install
npx remotion studio                                                   # aperçu
npx remotion render InterimAgentsDemo out/interim-agents-demo.mp4     # rendu MP4
```

- Effets réutilisables (caméra, iris, clic, curseur, glitch, texte cinétique, grain) : `src/fx.tsx`.
- Les 8 scènes : `src/reel.tsx` ; enchaînement et durées : `src/Video.tsx` (total dans `src/Root.tsx`).
