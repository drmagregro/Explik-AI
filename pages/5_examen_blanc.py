import streamlit as st

from coach.quiz import EXAMEN_MAX_QUESTIONS, LETTRES, GestionnaireQuiz
from services.erreurs import ErreurService
from storage.database import BaseDeDonnees

CLE_GESTION, CLE_BILAN = "examen_gestionnaire", "examen_bilan"


@st.cache_resource
def obtenir_base() -> BaseDeDonnees:
    return BaseDeDonnees()


st.set_page_config(page_title="Examen blanc", page_icon="⏱️")
st.title("Examen blanc")
base = obtenir_base()


@st.fragment(run_every=1)
def afficher_chrono(gestion: GestionnaireQuiz) -> None:
    """Le compte à rebours : seul ce bloc se rafraîchit chaque seconde."""
    restant = int(gestion.temps_restant())
    if restant <= 0:
        st.rerun()   # temps écoulé : le script principal rend la copie
    st.metric("⏱️ Temps restant", f"{restant // 60:02d}:{restant % 60:02d}")


def rendre(gestion: GestionnaireQuiz) -> None:
    reponses = []
    for i in range(len(gestion.examen.questions)):
        choix = st.session_state.get(f"examen_rep_{i}")
        reponses.append(choix[0] if choix else "")
    st.session_state[CLE_BILAN] = gestion.rendre_examen(reponses)


gestion = st.session_state.get(CLE_GESTION)
bilan = st.session_state.get(CLE_BILAN)

if bilan:
    st.subheader(f"Note : {bilan['note_sur_20']}/20 ({bilan['score']})")
    st.caption(f"{bilan['titre']} · {bilan['duree_minutes']} min sur {bilan['duree_prevue_minutes']} prévues")
    if bilan["temps_depasse"]:
        st.warning("Le temps était écoulé : la copie a été corrigée quand même.")
    st.dataframe([{"Notion": n, "Score": s} for n, s in bilan["score_par_notion"].items()], hide_index=True)
    if bilan["notions_a_revoir"]:
        st.info("À revoir : " + ", ".join(bilan["notions_a_revoir"]))
    st.subheader("Correction")
    for c in bilan["correction"]:
        with st.expander(f"{'✅' if c['correcte'] else '❌'} {c['numero']}. {c['question']}"):
            st.write(f"Ta réponse : {c['reponse_eleve'] or 'aucune'} · Bonne réponse : {c['bonne_reponse']}")
            st.write(c["explication"])
            st.caption(f"{c['chapitre']} · {c['notion'] or '—'}")
    if st.button("Nouvel examen"):
        st.session_state.pop(CLE_BILAN)
        st.session_state.pop(CLE_GESTION, None)
        st.rerun()

elif gestion and gestion.examen and not gestion.examen.rendu:
    if gestion.temps_restant() <= 0:
        rendre(gestion)
        st.rerun()
    afficher_chrono(gestion)
    for i, q in enumerate(gestion.examen.questions):
        st.markdown(f"**{i + 1}. {q['question']}**  \n_{q['chapitre']}_")
        st.radio("Réponse", [f"{lettre}) {texte}" for lettre, texte in zip(LETTRES, q["choix"])],
                 index=None, key=f"examen_rep_{i}", label_visibility="collapsed")
    if st.button("Rendre ma copie", type="primary"):
        rendre(gestion)
        st.rerun()

else:
    chapitres = [c for c in base.lister_chapitres() if c["texte"].strip()]
    if not chapitres:
        st.info("Aucun chapitre avec un cours : importe-en un dans la page Documents.")
        st.stop()
    titres = {c["id"]: c["titre"] for c in chapitres}
    choisis = st.multiselect("Chapitres", list(titres), format_func=titres.get)
    nombre = st.slider("Nombre de questions", 5, EXAMEN_MAX_QUESTIONS, EXAMEN_MAX_QUESTIONS)
    duree = st.number_input("Durée (minutes)", 1, 180, max(1, round(nombre * 1.5)))
    if st.button("Commencer l'examen", type="primary", disabled=not choisis):
        for cle in [k for k in st.session_state if k.startswith("examen_rep_")]:
            del st.session_state[cle]
        try:
            with st.spinner("Préparation du sujet…"):
                nouvelle = GestionnaireQuiz(base=base)
                nouvelle.creer_examen(choisis, nombre, int(duree))
        except ErreurService as erreur:
            st.error(str(erreur))
        else:
            st.session_state[CLE_GESTION] = nouvelle
            st.rerun()
