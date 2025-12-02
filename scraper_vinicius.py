import os, re, time, math, random, csv
import pandas as pd

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# ======= CONFIG =======
PLACE_URL   = "https://www.google.com/maps/place/Restaurante+Vin%C3%ADcius+e+Bossa+Nova+Bar/@-22.9855864,-43.203399,80m/data=!3m1!1e3!4m18!1m9!3m8!1s0x9bd51ac444287f:0xd6edee504f20bd11!2sRestaurante+e+Bar+Garota+de+Ipanema!8m2!3d-22.9852942!4d-43.2030211!9m1!1b1!16s%2Fg%2F1pt_6w7by!3m7!1s0x9bd51adb47e7e3:0xe070bd7e780d848a!8m2!3d-22.9855087!4d-43.2030396!9m1!1b1!16s%2Fg%2F1tp30lzm?authuser=0&entry=ttu&g_ep=EgoyMDI1MDkyNC4wIKXMDSoASAFQAw%3D%3D"
CSV_PATH    = os.path.join(os.getcwd(), "vinicius_reviews.csv")
MAX_REVIEWS = 2500          # guarda-chuva; pare quando atingir isso
BATCH_SAVE  = 100           # salva checkpoint a cada X reviews novas
MAX_IDLE_SCROLLS = 100      # para se não carregar nada novo após X scrolls
SCROLL_STEP = 1300          # pixels por scroll
# ======================

def log(msg): print(f"[SCRAPE] {msg}", flush=True)

def click_first(driver_or_el, candidates, wait_sec=12):
    for by, sel in candidates:
        try:
            el = WebDriverWait(driver_or_el, wait_sec).until(EC.element_to_be_clickable((by, sel)))
            driver_or_el.execute_script("arguments[0].click();", el)
            return True
        except:
            pass
    return False

def find_first(driver_or_el, candidates, wait_sec=12):
    for by, sel in candidates:
        try:
            return WebDriverWait(driver_or_el, wait_sec).until(EC.presence_of_element_located((by, sel)))
        except:
            pass
    return None

def get_text_safe(root, candidates):
    for by, sel in candidates:
        try:
            t = root.find_element(by, sel).text.strip()
            if t: return t
        except:
            pass
    return ""

def rating_from(element):
    try:
        aria = element.get_attribute("aria-label") or ""
        m = re.search(r"(\d+([.,]\d+)?)", aria)
        if m:
            return float(m.group(1).replace(",", "."))
    except:
        pass
    return None

def save_csv(rows, path):
    df = pd.DataFrame(rows)
    df.to_csv(path, index=False, encoding="utf-8-sig", quoting=csv.QUOTE_MINIMAL)
    log(f"CSV salvo: {path} | linhas: {len(df)}")

def bootstrap_driver():
    chrome_opts = Options()
    chrome_opts.add_argument("--lang=pt-PT")
    chrome_opts.add_argument("--disable-blink-features=AutomationControlled")
    chrome_opts.add_argument("--start-maximized")
    # se quiser headless (sem janela), descomente a linha abaixo:
    # chrome_opts.add_argument("--headless=new")
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()),
                              options=chrome_opts)
    return driver

def open_reviews_panel(driver):
    driver.get(PLACE_URL)
    time.sleep(3)

    # cookies
    click_first(driver, [
        (By.XPATH, "//button[contains(., 'Aceitar tudo')]"),
        (By.XPATH, "//button[contains(., 'Concordo')]"),
        (By.XPATH, "//button[contains(., 'Accept all')]"),
        (By.XPATH, "//button[contains(., 'I agree')]"),
    ], wait_sec=5)

    # críticas/avaliações/reviews
    ok = click_first(driver, [
        (By.XPATH, "//a//span[normalize-space()='Críticas']/ancestor::a"),
        (By.XPATH, "//button//span[normalize-space()='Críticas']/ancestor::button"),
        (By.XPATH, "//a//span[contains(translate(., 'ÁÂÃÀÉÊÍÓÔÕÚÜÇ', 'áâãàéêíóôõúüç'), 'avalia')]/ancestor::a"),
        (By.XPATH, "//button//span[contains(translate(., 'ÁÂÃÀÉÊÍÓÔÕÚÜÇ', 'áâãàéêíóôõúüç'), 'avalia')]/ancestor::button"),
        (By.XPATH, "//a//span[contains(., 'review')]/ancestor::a"),
        (By.XPATH, "//button//span[contains(., 'review')]/ancestor::button"),
    ])
    if not ok:
        log("Não cliquei no botão de avaliações (talvez já esteja na aba).")
    time.sleep(2)

    # container rolável
    container = find_first(driver, [
        (By.CSS_SELECTOR, "div[aria-label*='Críticas']"),
        (By.CSS_SELECTOR, "div[aria-label*='Avaliações']"),
        (By.CSS_SELECTOR, "div[aria-label*='Reviews']"),
        (By.CSS_SELECTOR, "div.m6QErb.DxyBCb.kA9KIf.dS8AEf"),
    ], wait_sec=10)

    if not container:
        log("Container específico não encontrado; vou usar <body> para rolar.")
        container = driver.find_element(By.TAG_NAME, "body")
    return container

def collect_visible_cards(driver):
    cards = []
    for sel in ["div.jftiEf", "div[data-review-id]",
                "div.gws-localreviews__general-reviews-block div.gws-localreviews__google-review"]:
        cards = driver.find_elements(By.CSS_SELECTOR, sel)
        if len(cards) >= 1:
            break
    return cards

def expand_more_in(card):
    click_first(card, [
        (By.XPATH, ".//button[contains(., 'Mais')]"),
        (By.XPATH, ".//button[contains(., 'More')]"),
    ], wait_sec=2)

def parse_card(card):
    AUTHOR = [(By.CSS_SELECTOR, ".d4r55"), (By.CSS_SELECTOR, "span.X5PpBb"),
              (By.CSS_SELECTOR, "a[aria-label*='Perfil']"), (By.CSS_SELECTOR, "a[aria-label*='profile']")]
    RATING = [(By.CSS_SELECTOR, "span.kvMYJc"), (By.CSS_SELECTOR, "span span[aria-label*='estrela']"),
              (By.CSS_SELECTOR, "span[aria-label*='star']")]
    DATE   = [(By.CSS_SELECTOR, ".rsqaWe"), (By.CSS_SELECTOR, "span.dehysf"), (By.CSS_SELECTOR, "span.PuaHbe")]
    TEXT   = [(By.CSS_SELECTOR, ".wiI7pd"), (By.CSS_SELECTOR, ".MyEned"),
              (By.CSS_SELECTOR, "span.wiI7pd"), (By.CSS_SELECTOR, "div.review-full-text")]

    expand_more_in(card)

    author = get_text_safe(card, AUTHOR)
    rating = None
    for by, sel in RATING:
        try:
            el = card.find_element(by, sel)
            rating = rating_from(el)
            if rating is not None:
                break
        except:
            pass
    date_txt = get_text_safe(card, DATE)
    text = get_text_safe(card, TEXT)

    return {"author": author, "rating": rating, "date": date_txt, "text": text}

def scrape_all():
    driver = bootstrap_driver()
    rows = []
    seen_ids = set()  # se existir um atributo data-review-id

    try:
        log("Abrindo painel de avaliações…")
        container = open_reviews_panel(driver)

        idle = 0
        last_count = 0

        # rolar até parar de carregar ou atingir MAX_REVIEWS
        while True:
            cards = collect_visible_cards(driver)

            # Coleta incremental dos cartões visíveis
            for card in cards:
                # tentar usar um id único se houver
                rid = card.get_attribute("data-review-id") or card.id
                if rid in seen_ids:
                    continue
                seen_ids.add(rid)

                rows.append(parse_card(card))

                # checkpoint
                if len(rows) % BATCH_SAVE == 0:
                    save_csv(rows, CSV_PATH)

                if len(rows) >= MAX_REVIEWS:
                    log("Atingiu MAX_REVIEWS — encerrando.")
                    save_csv(rows, CSV_PATH)
                    return

            # verificar progresso
            if len(rows) > last_count:
                last_count = len(rows)
                idle = 0
            else:
                idle += 1

            # rolar mais
            driver.execute_script("arguments[0].scrollTop = arguments[0].scrollTop + arguments[0].clientHeight;", container)
            time.sleep(random.uniform(0.9, 1.6))
            driver.execute_script(f"arguments[0].scrollTop = arguments[0].scrollTop + {SCROLL_STEP};", container)
            time.sleep(random.uniform(0.9, 1.6))

            # se ficar muito tempo sem progresso, parar
            if idle >= MAX_IDLE_SCROLLS:
                log("Sem progresso após vários scrolls — presumindo fim da lista.")
                break

        save_csv(rows, CSV_PATH)
        log("Concluído.")

    finally:
        try:
            driver.quit()
        except:
            pass

if __name__ == "__main__":
    if not PLACE_URL or PLACE_URL.startswith("COLE_AQUI"):
        raise SystemExit("Defina PLACE_URL com a URL da ficha no Google Maps.")
    scrape_all()
