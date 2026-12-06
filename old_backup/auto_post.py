import os, time, random
from pathlib import Path
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

BASE = Path(r"D:\JARVIS_AI")
DATA = BASE / "data"
PIC = DATA / "pic"
NOIDUNG = DATA / "noidung.txt"
GROUPS = DATA / "chrome" / "groups.txt"
DA_DANG = DATA / "chrome" / "da_dang.txt"

def lines(p):
    if not p.exists(): return []
    return [x.strip() for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

def imgs():
    if not PIC.exists(): return []
    return [str(f.resolve()) for f in sorted(PIC.iterdir()) if f.suffix.lower() in {".jpg",".jpeg",".png",".webp"}]

opts = Options()
coccoc_exe = r"C:\Program Files\CocCoc\Browser\Application\browser.exe"
if not os.path.exists(coccoc_exe):
    coccoc_exe = r"C:\Program Files (x86)\CocCoc\Browser\Application\browser.exe"
opts.binary_location = coccoc_exe
opts.add_argument(f'--user-data-dir={os.environ["LOCALAPPDATA"]}\\CocCoc\\Browser\\User Data')
opts.add_argument('--profile-directory=Default')
opts.add_argument('--disable-blink-features=AutomationControlled')

driver = webdriver.Chrome(options=opts)
wait = WebDriverWait(driver, 20)
done = set(lines(DA_DANG))
posts = lines(NOIDUNG)
pics = imgs()
groups = [g for g in lines(GROUPS) if g not in done]

try:
    for i, g in enumerate(groups):
        driver.get(g)
        time.sleep(random.uniform(5, 8))
        box = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[@role='button'][contains(.,'Bạn viết gì') or contains(.,'Tạo bài viết') or contains(.,'Write something')]")))
        box.click()
        time.sleep(2)
        editor = wait.until(EC.presence_of_element_located((By.XPATH, "//div[@role='textbox' and @contenteditable='true']")))
        editor.send_keys(posts[i % len(posts)])
        time.sleep(1.5)
        if pics:
            file_inputs = driver.find_elements(By.XPATH, "//input[@type='file']")
            if file_inputs:
                file_inputs[-1].send_keys("\n".join(pics))
                time.sleep(random.uniform(4, 7))
        btn = wait.until(EC.element_to_be_clickable((By.XPATH, "//div[@role='button' and (@aria-label='Đăng' or @aria-label='Post' or normalize-space(.)='Đăng' or normalize-space(.)='Post')]")))
        btn.click()
        time.sleep(random.uniform(5, 8))
        with DA_DANG.open("a", encoding="utf-8") as f:
            f.write(g + "\n")
        time.sleep(random.uniform(15, 25))
finally:
    driver.quit()

