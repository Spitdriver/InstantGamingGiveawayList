# ...existing code...
import json
import logging
import re
import time
from pathlib import Path

import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

# --- Paths ---
ROOT = Path(__file__).resolve().parent
JSON_PATH = ROOT / "json_sorted.json"

# --- Config ---
UPDATE_LIST = True
PARTICIPATE_GIVEAWAY = True

JSON_URLS = [
    "https://raw.githubusercontent.com/Spitdriver/InstantGamingGiveawayList/main/json.json",
    "https://raw.githubusercontent.com/MaitreGEEK/InstantGamingGiveawayList/main/json.json",
    "https://raw.githubusercontent.com/enzomtpYT/InstantGamingGiveawayList/main/json.json",
    "https://raw.githubusercontent.com/EliezerLaraM/InstantGamingGiveawayList/main/json.json",
    "https://raw.githubusercontent.com/pheugi/InstantGamingGiveawayList/main/json.json",
    "https://raw.githubusercontent.com/RexG64/IGGiveawayList/main/json.json",
]

EDGE_PROFILE = r"Z:\bardo\Selenium\EdgeProfile"

DELAY_SEC = 0.5
TIMEOUT_SEC = 5.0

dead_patterns = [
    re.compile(r"ce giveaway est termin[ée]", re.IGNORECASE),
    re.compile(r"giveaway.*(ended|finished|expired|not found)", re.IGNORECASE),
    re.compile(r"concours.*introuvable", re.IGNORECASE),
    re.compile(r"page.*not.*exist", re.IGNORECASE),
    re.compile(r"erreur\s*404", re.IGNORECASE),
    re.compile(r"f[ée]licitations\s+[àa]\s+notre\s+gagnant", re.IGNORECASE),
]

alive_patterns = [
    re.compile(r"prochain tirage au sort", re.IGNORECASE),
    re.compile(r"next draw", re.IGNORECASE),
    re.compile(r"rejoindre le concours", re.IGNORECASE),
    re.compile(r"prochain\s+tirage\s+au\s+sort", re.IGNORECASE),
    re.compile(r"next\s+draw", re.IGNORECASE),
    re.compile(r'"canParticipate"\s*:\s*true', re.IGNORECASE),
    # Ajoute ici une expression précise propre au bouton/bloc actif sur Instant Gaming
]

biweekly_patterns = [
    re.compile(r"toutes les 2 semaines", re.IGNORECASE),
    re.compile(r"bi-weekly", re.IGNORECASE),
    re.compile(r"biweekly", re.IGNORECASE),
]

# --- Helpers ---
def format_giveaway_link(url: str, avatar_url: str, tag: str) -> str:
    safe_tag = tag.replace('"', "&quot;")
    return (
        f'    <a class="giveaway" href="{url}" target="_blank" rel="Spitdriver">\n'
        f'        <img src="{avatar_url}" alt="{safe_tag}" width="76" height="76" />\n'
        f'    </a>'
    )

def fetch_json(url: str):
    """Récupère un JSON depuis une URL et le renvoie sous forme de dict ou de liste."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.json()
    except Exception as exc:
        logging.warning("Impossible de récupérer %s : %s", url, exc)
        return {}

def collect_slugs_from_data(data):
    """Extrait les slugs présents dans un objet JSON de type {'alive': [...], 'dead': [...]}."""
    if not isinstance(data, dict):
        return set()

    slugs = set()
    for key in ("alive", "dead"):
        for slug in data.get(key, []):
            if isinstance(slug, str):
                slugs.add(slug.strip().lower())
    return slugs

def load_local_data(path: Path):
    """Charge le JSON local si disponible."""
    if not path.exists():
        return {}

    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data
    except Exception as exc:
        logging.warning("Erreur lecture du JSON local '%s' : %s", path, exc)
        return {}

def write_json(path: Path, payload: dict):
    """Écrit le fichier JSON final."""
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)

def merge_sources():
    """Fusionne les sources externes et le JSON local pour obtenir la liste unique des slugs."""
    all_slugs = set()

    for url in JSON_URLS:
        data = fetch_json(url)
        all_slugs |= collect_slugs_from_data(data)

    local_data = load_local_data(JSON_PATH)
    all_slugs |= collect_slugs_from_data(local_data)

    return sorted(all_slugs, key=str.lower)

def build_edge_options(profile_path: str):
    """Configure Edge pour un profil utilisateur donné."""
    options = Options()
    options.add_argument("--log-level=3")
    options.add_experimental_option("excludeSwitches", ["enable-automation", "enable-logging"])
    options.add_experimental_option("useAutomationExtension", False)
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument(f"user-data-dir={profile_path}")
    options.add_argument("--disable-features=ExtensionsToolbarMenu")
    options.add_argument("--process-per-site")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--no-sandbox")
    return options

def check_giveaway(slug: str, monthly_links: str, biweekly_links: str, dead_links: str) -> bool:
    """
    Vérifie si un giveaway est actif ou non.
    Renvoie True si actif, False si inactif, None si indéterminé.
    """
    url = f"https://www.instant-gaming.com/fr/giveaway/{slug}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    try:
        response = requests.get(url, headers=headers, timeout=TIMEOUT_SEC)
        if response.status_code == 404:
            return False, monthly_links, biweekly_links, dead_links
        with open(f"debug\\giveaway_{slug}.html", "w", encoding="utf-8") as fichier:
            fichier.write(response.text)
        html = response.text.lower()
        
        soup = BeautifulSoup(html, "html.parser")
        
        # On cible en priorité le conteneur du giveaway s'il existe
        giveaway_box = soup.select_one("#giveaway-app, .giveaway-container")
        target_node = giveaway_box if giveaway_box else soup

        for tag in target_node(["script", "style", "noscript"]):
            tag.decompose()

        text = re.sub(r"\s+", " ", target_node.get_text(" ", strip=True))
        
        try:
            img = giveaway_box.select_one(".header img.avatar-contest")
        except AttributeError:
            img = None
        if img:
            avatar_url = img.get("data-src")
            nickname = img.get("alt")
        
        if any(pattern.search(text) for pattern in dead_patterns):
            if img:
                dead_links=dead_links + format_giveaway_link(url, avatar_url, nickname) + "\n"
            
            return False, monthly_links, biweekly_links, dead_links

        if any(pattern.search(text) for pattern in alive_patterns):
            if img:
                if any(pattern.search(text) for pattern in biweekly_patterns):
                    biweekly_links=biweekly_links + format_giveaway_link(url, avatar_url, nickname) + "\n"  
                else:
                    monthly_links=monthly_links + format_giveaway_link(url, avatar_url, nickname) + "\n"
            return True, monthly_links, biweekly_links, dead_links
        
        # Si aucune indication évidente, on garde une logique prudente
        if img:
            monthly_links=monthly_links + format_giveaway_link(url, avatar_url, nickname) + "\n"
        return response.ok, monthly_links, biweekly_links, dead_links
                
    except requests.RequestException as exc:
        logging.warning("Erreur réseau pour %s : %s", slug, exc)
        return None, monthly_links, biweekly_links, dead_links

def refresh_json_file():
    """Récupère toutes les sources, teste chaque slug, puis écrit le JSON final."""
    logging.info("Phase 1 : récupération et fusion des sources...")
    slugs = merge_sources()
    logging.info("Nombre total de slugs uniques : %s", len(slugs))

    alive = []
    dead = []
    monthly_links = ""
    biweekly_links = ""
    dead_links = ""

    logging.info("Phase 2 : analyse des giveaways...")
    for index, slug in enumerate(slugs, start=1):
        status, monthly_links, biweekly_links, dead_links = check_giveaway(slug, monthly_links, biweekly_links, dead_links)

        if status is True:
            alive.append(slug)
        elif status is False:
            dead.append(slug)
        else:
            # En cas d'erreur réseau / indéterminé, on le considère comme mort pour éviter les faux positifs
            dead.append(slug)

        logging.info("[%s/%s] %s -> %s", index, len(slugs), slug, "ALIVE" if status is True else "DEAD")

        if index < len(slugs):
            time.sleep(DELAY_SEC)

    payload = {
        "alive": sorted(alive, key=str.lower),
        "dead": sorted(dead, key=str.lower),
    }

    write_json(JSON_PATH, payload)
    logging.info("Phase 3 : fichier %s généré.", JSON_PATH)
    logging.info("Alive : %s", len(payload["alive"]))
    logging.info("Dead : %s", len(payload["dead"]))

    readme_path = Path("README.md")
    try:
        readme_path.parent.mkdir(parents=True, exist_ok=True)
    except:
        pass
    readme_path.write_text(f'# InstantGaming\'s Giveaway \n'
        f'All the credit goes to [enzomtpYT](https://github.com/enzomtpYT/InstantGamingGiveawayList). \n'
        f'\n'
        f'## How do i do?\n'
        f'\n'
        f'### Manually\n'
        f'\n'
        f'You just need to create an account on Instant Gaming Website, click on each image below and follow the instruction given by the website!\n'
        f'\n'
        f'### Automatic\n'
        f'\n'
        f'Install [this userscript](https://github.com/enzomtpYT/InstantGaming-Giveaway-AutoParticipate) and let it automatically participate.\n'
        f'\n\n'
        f'### Monthly giveaways\n\n'
        f'<p id="Monthly giveaways" align="left">\n'
        f'{monthly_links}\n'
        f'</p>\n\n'
        f'### Bi-weekly giveaways\n\n'
        f'<p id="Bi-weekly giveaways" align="left">\n'
        f'{biweekly_links}\n'
        f'</p>\n\n'
        f'### Not working anymore\n\n'
        f'<p align="left">\n'
        f'{dead_links}\n'
        f'</p>\n',
        encoding="utf-8"
    )

    return payload

def load_existing_json():
    """Lit le JSON local déjà existant."""
    data = load_local_data(JSON_PATH)
    if not isinstance(data, dict):
        raise ValueError("Le JSON local est invalide ou vide.")

    alive = data.get("alive", [])
    dead = data.get("dead", [])

    return {
        "alive": sorted(alive, key=str.lower),
        "dead": sorted(dead, key=str.lower),
    }

def open_alive_giveaways(giveaways):
    """
    Ouvre les giveaways actifs dans Edge.
    - ouvre chaque page dans un nouvel onglet,
    - vérifie le chargement,
    - détecte les popups de type 'Réessayez',
    - ferme les onglets par batch pour éviter la saturation.
    """
    logging.info("Phase 4 : ouverture des giveaways actifs...")

    browser = webdriver.Edge(options=build_edge_options(EDGE_PROFILE))
    main_window = browser.current_window_handle

    try:
        for index, slug in enumerate(giveaways, start=1):
            url = f"https://www.instant-gaming.com/fr/giveaway/{slug}"
            browser.execute_script("window.open(arguments[0], '_blank');", url)
            handle = browser.window_handles[-1]
            browser.switch_to.window(handle)

            try:
                WebDriverWait(browser, 15).until(
                    lambda d: d.execute_script("return document.readyState") == "complete"
                )
            except Exception:
                logging.warning("Le chargement de %s n'a pas terminé proprement.", slug)

            try:
                page_text = browser.page_source.lower()
                if "réessayez" in page_text or "reessayez" in page_text:
                    logging.warning("Popup 'Réessayez' détecté sur %s. Rafraîchissement...", slug)
                    browser.refresh()
                    time.sleep(3)
            except Exception as exc:
                logging.warning("Impossible de vérifier le popup sur %s : %s", slug, exc)

            time.sleep(2)

            if index % 10 == 0:
                logging.info("Nettoyage des onglets après %s ouvert(s)...", index)
                for handle in list(browser.window_handles):
                    if handle != main_window:
                        try:
                            browser.switch_to.window(handle)
                            browser.close()
                        except Exception as exc:
                            logging.warning("Impossible de fermer l'onglet %s : %s", handle, exc)
                browser.switch_to.window(main_window)
                time.sleep(2)

    finally:
        try:
            browser.quit()
        except Exception:
            pass

def main():
    try:
        if UPDATE_LIST:
            data = refresh_json_file()
        else:
            data = load_existing_json()

        if PARTICIPATE_GIVEAWAY:
            if not data.get("alive"):
                logging.warning("Aucun giveaway actif trouvé dans le fichier JSON.")
                return

            open_alive_giveaways(data["alive"])
        else:
            logging.info("Participation désactivée. Fin du script.")

    except Exception as exc:
        logging.exception("Erreur fatale durant l'exécution : %s", exc)
        raise

if __name__ == "__main__":
    main()