from datetime import date

import streamlit as st

import config

from agents import lister_etapes
from agents.orchestrateur import Orchestrateur
from coach.cours import PHOTO_JOINTE
from services.erreurs import ErreurService
from services.images import ServiceImage
from services.llm import ActionEnAttente, ServiceLLM
from services.stt import ServiceSTT
from services.tts import ServiceTTS
from storage.database import BaseDeDonnees


@st.cache_resource
def obtenir_service_llm() -> ServiceLLM:
    return ServiceLLM()


@st.cache_resource
def obtenir_service_stt() -> ServiceSTT:
    return ServiceSTT()


@st.cache_resource
def obtenir_service_tts() -> ServiceTTS:
    return ServiceTTS()


@st.cache_resource
def obtenir_base() -> BaseDeDonnees:
    return BaseDeDonnees()


@st.cache_resource
def obtenir_orchestrateur() -> Orchestrateur:
    return Orchestrateur(obtenir_service_llm(), obtenir_base())


class AvertissementRGPD:
    """Dit à l'élève où partent ses données, avant qu'il n'envoie quoi que ce soit (tâche 44).

    Son accord (« J'ai compris ») est gardé en base, dans profil.rgpd_accepte :
    le message ne revient pas à chaque lancement, mais reste consultable dans la barre latérale.
    """

    TEXTE = (
        "- Ce que tu écris, tes **photos** et ta **voix** sont envoyés à **Groq** (serveurs aux "
        "États-Unis) pour que le coach puisse répondre. Groq ne les garde pas, sauf jusqu'à "
        "30 jours en cas d'erreur technique ou d'abus suspecté.\n"
        "- Si tu actives la **réponse vocale**, le texte des réponses du coach est envoyé à "
        "**Microsoft** pour fabriquer la voix.\n"
        "- Ton profil, tes cours et tes résultats restent **sur cet ordinateur**. Les photos et "
        "l'audio ne sont pas gardés.\n"
        "- N'envoie **pas d'informations personnelles sensibles** (santé, adresse, mots de "
        "passe…).\n"
        "- Si tu as **moins de 15 ans**, lis ce message avec un parent."
    )
    CASE = "J'ai compris comment mes données sont utilisées"

    def __init__(self, base: BaseDeDonnees):
        self.base = base

    def est_necessaire(self) -> bool:
        return not self.base.rgpd_accepte()

    def afficher(self) -> None:
        """Écran affiché tant que l'élève n'a pas accepté (profil créé avant la tâche 44, seed)."""
        st.title("Explik AI")
        st.subheader("🔒 Avant de continuer : tes données")
        st.markdown(self.TEXTE)
        compris = st.checkbox(self.CASE)
        if st.button("Continuer", type="primary", disabled=not compris):
            self.base.accepter_rgpd()
            st.rerun()

    @classmethod
    def afficher_rappel(cls) -> None:
        """Le même message, replié dans la barre latérale : consultable à tout moment."""
        with st.expander("🔒 Tes données"):
            st.markdown(cls.TEXTE)


class QuestionnaireAccueil:
    """Première connexion : recueille ce dont le coach a besoin pour planifier (tâche 17).

    Affiché à la place du chat tant que la base ne contient pas de profil.
    Une fois le profil enregistré, il ne revient plus.
    """

    TYPES_OBJECTIF = ["Examen", "Partiel", "Concours", "Contrôle continu", "Autre"]
    NIVEAUX = ["Débutant", "Moyen", "Bon", "Très bon"]

    def __init__(self, base: BaseDeDonnees):
        self.base = base

    def est_necessaire(self) -> bool:
        return self.base.obtenir_profil() is None

    def afficher(self) -> None:
        st.title("Explik AI")
        st.write("Quelques questions pour que ton coach adapte ses conseils et ton planning. "
                 "Tu ne les verras qu'une fois.")
        # st.form : rien n'est envoyé (ni la page relancée) avant le clic sur « Commencer »
        with st.form("questionnaire_accueil"):
            prenom = st.text_input("Ton prénom")
            type_objectif = st.selectbox("Tu prépares…", self.TYPES_OBJECTIF)
            precision = st.text_input("Lequel exactement ?",
                                      placeholder="Ex. : partiel de biologie du semestre 1")
            matieres = st.text_input("Matières à réviser (séparées par des virgules)",
                                     placeholder="Ex. : Maths, Biologie")
            gauche, droite = st.columns(2)
            niveau_actuel = gauche.select_slider("Niveau actuel", self.NIVEAUX, value="Moyen")
            niveau_vise = droite.select_slider("Niveau visé", self.NIVEAUX, value="Bon")
            echeance = st.date_input("Date de l'échéance", min_value=date.today(),
                                     format="DD/MM/YYYY")
            minutes = st.number_input("Temps disponible par jour (minutes)",
                                      min_value=10, max_value=480, value=45, step=5)
            difficultes = st.text_area("Difficultés connues (facultatif)",
                                       placeholder="Ex. : je confonds mitose et méiose")
            # Avertissement RGPD (tâche 44) : lu et accepté avant le premier message
            st.markdown("**🔒 Tes données**")
            st.markdown(AvertissementRGPD.TEXTE)
            compris = st.checkbox(AvertissementRGPD.CASE)
            valide = st.form_submit_button("Commencer", type="primary")

        if valide:
            self._enregistrer(prenom, type_objectif, precision, matieres, niveau_actuel,
                              niveau_vise, echeance, minutes, difficultes, compris)

    def _enregistrer(self, prenom: str, type_objectif: str, precision: str, matieres: str,
                     niveau_actuel: str, niveau_vise: str, echeance: date, minutes: int,
                     difficultes: str, compris: bool) -> None:
        noms_matieres = [m.strip() for m in matieres.split(",") if m.strip()]
        if not prenom.strip() or not precision.strip() or not noms_matieres:
            st.error("Indique au moins ton prénom, ce que tu prépares et une matière.")
            return
        if not compris:
            st.error("Lis le message sur tes données et coche « J'ai compris » pour commencer.")
            return
        # Les matières d'abord : le profil marque la fin du questionnaire. Si on l'écrivait
        # en premier et que la suite échouait, le questionnaire ne reviendrait plus.
        self.base.ajouter_matieres(noms_matieres)
        self.base.enregistrer_profil(
            prenom=prenom.strip(),
            objectif=f"{type_objectif} : {precision.strip()}",
            niveau_actuel=niveau_actuel,
            niveau_vise=niveau_vise,
            echeance=echeance.isoformat(),
            minutes_par_jour=int(minutes),
            difficultes=difficultes.strip(),
        )
        self.base.accepter_rgpd()   # après le profil : la ligne profil doit exister
        st.rerun()


class InterfaceChat:

    CLE_HISTORIQUE = "messages"
    CLE_ACTION = "action_en_attente"   # action sensible qui attend Confirmer / Annuler
    CLE_VOIX = "reponse_vocale"        # position de l'interrupteur « Réponse vocale »

    def __init__(self, orchestrateur: Orchestrateur, service_image: ServiceImage,
                 service_stt: ServiceSTT, service_tts: ServiceTTS):
        self.service_tts = service_tts
        self.service_stt = service_stt
        self.orchestrateur = orchestrateur
        self.service_image = service_image
        # Crée l'historique au tout premier chargement uniquement
        if self.CLE_HISTORIQUE not in st.session_state:
            st.session_state[self.CLE_HISTORIQUE] = []

    @property
    def historique(self) -> list[dict]:
        """La conversation en cours, stockée dans la mémoire de Streamlit."""
        return st.session_state[self.CLE_HISTORIQUE]

    def afficher_barre_laterale(self) -> None:
        with st.sidebar:
            st.title("Coach de révision")
            if st.button("Nouvelle conversation", width="stretch"):
                st.session_state[self.CLE_HISTORIQUE] = []
                st.session_state.pop(self.CLE_ACTION, None)
                st.rerun()
            # key= : Streamlit garde la position de l'interrupteur d'un message à l'autre
            st.toggle("🔊 Réponse vocale", key=self.CLE_VOIX,
                      help="Le coach lit chaque réponse à voix haute.")
            AvertissementRGPD.afficher_rappel()

    def afficher_historique(self) -> None:
        for message in self.historique:
            with st.chat_message(message["role"]):
                if message.get("image"):
                    st.image(message["image"], width=300)
                self._afficher_texte(message)
                if message.get("audio"):   # pour réécouter, sans relancer la lecture
                    st.audio(message["audio"], format="audio/mpeg")

    @staticmethod
    def _afficher_texte(message: dict) -> None:
        """Signale un message dicté pour que l'utilisateur voie ce qui a été compris."""
        if message.get("vocal"):
            st.caption("🎤 Message dicté, transcription automatique :")
        if "agents" in message:
            InterfaceChat._afficher_etapes(message)
        if message.get("decision"):
            st.caption(message["decision"])
        st.markdown(message["content"])

    @staticmethod
    def _afficher_etapes(message: dict) -> None:
        """Quel agent a répondu et avec quels outils, dans un bloc repliable (tâche 42)."""
        agents = ", ".join(message["agents"]) or "Orchestrateur"
        etapes = message.get("etapes", [])
        if not etapes:
            detail = "aucun outil"
        else:
            detail = f"{len(etapes)} outil{'s' if len(etapes) > 1 else ''}"
        with st.expander(f"🤖 {agents} · {detail}"):
            if not etapes:
                st.caption("Réponse directe, sans outil.")
            for etape in etapes:
                st.markdown(f"**{etape.agent}** → `{etape.outil}` {etape.arguments}")

    def afficher_validation(self) -> None:
        """Le modèle propose, l'élève décide : une action sensible attend un clic.

        Streamlit relance tout le script à chaque clic : l'action en attente vit donc
        dans session_state, pas dans une variable.
        """
        action: ActionEnAttente | None = st.session_state.get(self.CLE_ACTION)
        if action is None:
            return
        with st.chat_message("assistant"):
            st.warning(f"**Action à confirmer** : {action.resume}", icon="⚠️")
            confirmer, annuler = st.columns(2)
            if confirmer.button("Confirmer", type="primary", width="stretch"):
                self._decider(action, accepte=True)
            if annuler.button("Annuler", width="stretch"):
                self._decider(action, accepte=False)

    def _decider(self, action: ActionEnAttente, accepte: bool) -> None:
        """Exécute (ou refuse) l'action, puis laisse l'agent terminer sa réponse."""
        # La décision est prise : on la retire tout de suite pour qu'elle ne serve qu'une fois
        del st.session_state[self.CLE_ACTION]
        decision = ("✅ Confirmé : " if accepte else "❌ Annulé : ") + action.resume
        agents = [action.agent.capitalize()] if action.agent else []
        etapes = []
        with st.spinner("Le coach reprend…"):
            try:
                resultat = self.orchestrateur.reprendre(action, accepte)
                texte = resultat.texte
                if action.agent:
                    etapes = lister_etapes(action.agent, resultat.appels)
            except ErreurService as erreur:
                texte = f"Le coach n'a pas pu terminer sa réponse : {erreur}"
        self.historique.append({"role": "assistant", "content": texte, "agents": agents,
                                "etapes": etapes, "decision": decision})
        st.rerun()

    def _transcrire(self, audio) -> str | None:
        """Transcrit l'audio du micro. Renvoie None (et affiche l'erreur) en cas d'échec."""
        with st.spinner("Transcription en cours…"):
            try:
                return self.service_stt.transcrire(audio.getvalue(), nom_fichier=audio.name).texte
            except ErreurService as erreur:
                st.error(str(erreur))
                return None

    def _lire_a_voix_haute(self, texte: str) -> bytes | None:
        """Synthétise la réponse et la joue tout de suite. Renvoie l'audio, ou None."""
        with st.spinner("Préparation de la voix…"):
            try:
                audio = self.service_tts.synthetiser(texte).audio
            except ErreurService as erreur:
                # Le texte est déjà affiché : seule la voix manque, donc un simple avertissement
                st.warning(str(erreur))
                return None
        st.audio(audio, format="audio/mpeg", autoplay=True)
        return audio

    def _photo_jointe(self) -> bytes | None:
        """La photo du dernier message de l'élève, s'il en a joint une."""
        dernier = self.historique[-1] if self.historique else {}
        return dernier.get("image")

    def _messages_pour_api(self) -> list[dict]:
        """Traduit l'historique au format de l'API : du texte seulement.

        Le modèle de l'orchestrateur ne lit pas les images. Une photo est signalée par une
        mention dans le texte ; c'est l'agent Lecture qui la lit, avec ses outils (tâche 20).
        """
        messages = []
        for i, message in enumerate(self.historique):
            contenu = message["content"]
            if message.get("image"):
                dernier = i == len(self.historique) - 1
                contenu += ("\n[Photo jointe]" if dernier
                            else "\n[Une photo avait été jointe à ce message.]")
            messages.append({"role": message["role"], "content": contenu})
        return messages

    def traiter_saisie(self) -> None:
        saisie = st.chat_input(
            "Pose ta question, joins une photo ou dicte avec le micro…",
            accept_file=True,
            file_type=ServiceImage.FORMATS_ACCEPTES,
            accept_audio=True,
            audio_sample_rate=config.AUDIO_FREQUENCE_HZ,
            # Pas de nouvelle question tant qu'une action attend la décision de l'élève
            disabled=self.CLE_ACTION in st.session_state,
        )
        if not saisie:
            return

        # Message vocal : on le transcrit, puis il est traité comme un message écrit
        vocal = saisie.audio is not None
        if vocal:
            question = self._transcrire(saisie.audio)
            if question is None:
                return
            if saisie.text:
                question = f"{saisie.text}\n\n{question}"
        else:
            question = saisie.text or "Voici la photo d'une page de mon cours."

        image = None
        if saisie.files:
            try:
                image = self.service_image.preparer(saisie.files[0].getvalue())
            except ErreurService as erreur:
                st.error(str(erreur))
                return

        message = {"role": "user", "content": question}
        if image:
            message["image"] = image
        if vocal:
            message["vocal"] = True
        self.historique.append(message)

        with st.chat_message("user"):
            if image:
                st.image(image, width=300)
            self._afficher_texte(message)

        with st.chat_message("assistant"):
            try:
                reponse = self._repondre()
            except ErreurService as erreur:
                st.error(str(erreur))
                # on retire la question restée sans réponse : l'utilisateur peut la renvoyer
                self.historique.pop()
                return

            if reponse is not None and st.session_state.get(self.CLE_VOIX):
                audio = self._lire_a_voix_haute(reponse["content"])
                if audio:
                    reponse["audio"] = audio   # gardé pour pouvoir la réécouter

        if reponse is None:   # une action attend la confirmation : on affiche les boutons
            st.rerun()
        self.historique.append(reponse)

    def _repondre(self) -> dict | None:
        """Affiche la réponse du coach et la renvoie, prête à entrer dans l'historique.

        Tout passe par l'orchestrateur, photos comprises : il répond lui-même ou délègue à
        un agent. Sa réponse arrive d'un bloc, après la boucle des agents, donc sans streaming.
        Une photo est déposée dans PHOTO_JOINTE le temps de la réponse : c'est là que les
        outils de l'agent Lecture viennent la chercher.
        Renvoie None si un agent demande une action sensible : elle attend dans session_state.
        """
        jeton = PHOTO_JOINTE.set(self._photo_jointe())
        try:
            with st.spinner("Le coach réfléchit…"):
                resultat = self.orchestrateur.run(self._messages_pour_api())
        finally:
            PHOTO_JOINTE.reset(jeton)   # la photo ne sert qu'à ce message
        if resultat.en_attente:
            st.session_state[self.CLE_ACTION] = resultat.en_attente
            return None
        # demander_agent_quiz -> Quiz ; leurs outils internes sont dans resultat.etapes
        agents = [appel.nom.removeprefix("demander_agent_").capitalize() for appel in resultat.appels]
        reponse = {"role": "assistant", "content": resultat.texte, "agents": agents,
                   "etapes": resultat.etapes}
        self._afficher_texte(reponse)
        return reponse

    def lancer(self) -> None:
        self.afficher_barre_laterale()
        self.afficher_historique()
        self.afficher_validation()
        self.traiter_saisie()


def main() -> None:
    """Point d'entrée : questionnaire à la première connexion, puis avertissement RGPD
    s'il n'a pas encore été accepté, chat ensuite."""
    st.set_page_config(page_title="Coach de révision", page_icon="🎓")
    questionnaire = QuestionnaireAccueil(obtenir_base())
    avertissement = AvertissementRGPD(obtenir_base())
    if questionnaire.est_necessaire():
        questionnaire.afficher()
    elif avertissement.est_necessaire():
        avertissement.afficher()
    else:
        InterfaceChat(obtenir_orchestrateur(), ServiceImage(), obtenir_service_stt(),
                      obtenir_service_tts()).lancer()


if __name__ == "__main__":
    main()