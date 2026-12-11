import sys, subprocess
from gtts import gTTS
out = sys.argv[1]
T = [
 "Interim Agents. Une agence d'intérim où des agents IA font le travail répétitif, et où l'humain garde chaque décision.",
 "Les agents ne touchent jamais la base de données. Ils passent par des outils MCP, qui appellent l'API. Seule l'API écrit en base.",
 "Un candidat postule sur le portail. n8n déclenche l'agent Recruteur, qui note la candidature et explique sa note à partir des faits du CV.",
 "Chaque action d'agent est journalisée, et visible en direct. Ici, l'agent de suivi tente une suppression : refusée, il n'en a pas le droit.",
 "Rien de sensible ne part sans validation humaine. Le recruteur valide, puis le candidat réserve lui-même son créneau d'entretien.",
 "Un besoin client arrive sur Telegram. L'orchestrateur crée la mission, délègue la recherche au Recruteur, puis prépare une proposition, en attente de validation.",
 "Ce CV cache une instruction pour l'IA. L'agent la repère, l'ignore, et la signale : un CV est une donnée, jamais un ordre.",
 "Interim Agents : validation humaine, traçabilité, moindre privilège. Prêt à se brancher sur vos outils.",
]
for i, t in enumerate(T, 1):
    raw = f"{out}/raw{i}.mp3"
    gTTS(t, lang="fr", tld="fr").save(raw)
    subprocess.run(["ffmpeg","-v","error","-y","-i",raw,"-filter:a","atempo=1.12,loudnorm=I=-16:TP=-1.5","-ar","44100",f"{out}/vo{i}.mp3"], check=True)
    d = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",f"{out}/vo{i}.mp3"],capture_output=True,text=True).stdout.strip()
    print(i, d)
