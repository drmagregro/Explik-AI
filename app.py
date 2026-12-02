from datetime import date

import streamlit as st

import config

from agents.orchestrateur import Orchestrateur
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
def obtenir_service_vision() -> ServiceLLM:
    return ServiceLLM.vision()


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
        st.title("Bienvenue 👋")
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
            valide = st.form_submit_button("Commencer", type="primary")

        if valide:
            self._enregistrer(prenom, type_objectif, precision, matieres, niveau_actuel,
                              niveau_vise, echeance, minutes, difficultes)

    def _enregistrer(self, prenom: str, type_objectif: str, precision: str, matieres: str,
                     niveau_actuel: str, niveau_vise: str, echeance: date, minutes: int,
                     difficultes: str) -> None:
        noms_matieres = [m.strip() for m in matieres.split(",") if m.strip()]
        if not prenom.strip() or not precision.strip() or not noms_matieres:
            st.error("Indique au moins ton prénom, ce que tu prépares et une matière.")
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
        st.rerun()


class InterfaceChat:

    CLE_HISTORIQUE = "messages"
    CLE_ACTION = "action_en_attente"   # action sensible qui attend Confirmer / Annuler
    CLE_VOIX = "reponse_vocale"        # position de l'interrupteur « Réponse vocale »

    def __init__(self, orchestrateur: Orchestrateur, service_vision: ServiceLLM,
                 service_image: ServiceImage, service_stt: ServiceSTT,
                 service_tts: ServiceTTS):
        self.service_tts = service_tts
        self.service_stt = service_stt
        self.orchestrateur = orchestrateur
        self.service_vision = service_vision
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
        if message.get("agents"):
            st.caption("🤖 " + ", ".join(message["agents"]))
        if message.get("decision"):
            st.caption(message["decision"])
        st.markdown(message["content"])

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
        with st.spinner("Le coach reprend…"):
            try:
                texte = self.orchestrateur.reprendre(action, accepte).texte
            except ErreurService as erreur:
                texte = f"Le coach n'a pas pu terminer sa réponse : {erreur}"
        agents = [action.agent.capitalize()] if action.agent else []
        self.historique.append({"role": "assistant", "content": texte, "agents": agents,
                                "decision": decision})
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

    def _contient_image(self) -> bool:
        return any(message.get("image") for message in self.historique)

    def _messages_pour_api(self) -> list[dict]:
        """Traduit l'historique au format de l'API, en n'envoyant que la dernière image."""
        indices_images = [i for i, m in enumerate(self.historique) if m.get("image")]
        derniere_image = indices_images[-1] if indices_images else None

        messages = []
        for i, message in enumerate(self.historique):
            if i == derniere_image:
                contenu = [
                    {"type": "text", "text": message["content"]},
                    {"type": "image_url",
                     "image_url": {"url": ServiceImage.vers_data_url(message["image"])}},
                ]
            elif message.get("image"):
                contenu = message["content"] + "\n[Une image avait été jointe à ce message.]"
            else:
                contenu = message["content"]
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
            question = saisie.text or "Décris cette image."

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

        Avec une image : le modèle vision, en streaming (l'agent Lecture ne lit pas encore les photos).
        Sinon : l'orchestrateur, qui répond lui-même ou délègue à un agent. Sa réponse arrive
        d'un bloc, après la boucle des agents, donc sans streaming.
        Renvoie None si un agent demande une action sensible : elle attend dans session_state.
        """
        if self._contient_image():
            # write_stream affiche les morceaux au fil de l'eau et renvoie le texte complet
            texte = st.write_stream(self.service_vision.generer_stream(self._messages_pour_api()))
            return {"role": "assistant", "content": texte}

        with st.spinner("Le coach réfléchit…"):
            resultat = self.orchestrateur.run(self._messages_pour_api())
        if resultat.en_attente:
            st.session_state[self.CLE_ACTION] = resultat.en_attente
            return None
        # demander_agent_quiz -> Quiz : on garde seulement les agents, pas leurs outils internes
        agents = [appel.nom.removeprefix("demander_agent_").capitalize() for appel in resultat.appels]
        reponse = {"role": "assistant", "content": resultat.texte, "agents": agents}
        self._afficher_texte(reponse)
        return reponse

    def lancer(self) -> None:
        self.afficher_barre_laterale()
        self.afficher_historique()
        self.afficher_validation()
        self.traiter_saisie()


def main() -> None:
    """Point d'entrée : questionnaire à la première connexion, chat ensuite."""
    st.set_page_config(page_title="Coach de révision", page_icon="🎓")
    questionnaire = QuestionnaireAccueil(obtenir_base())
    if questionnaire.est_necessaire():
        questionnaire.afficher()
    else:
        InterfaceChat(obtenir_orchestrateur(), obtenir_service_vision(), ServiceImage(),
                      obtenir_service_stt(), obtenir_service_tts()).lancer()


if __name__ == "__main__":
    main()