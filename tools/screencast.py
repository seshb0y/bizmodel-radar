"""Скринкаст отчёта с титрами: python tools/screencast.py  →  screencast.mp4

Снимает result/report.html целиком через headless Chrome, затем ffmpeg прокручивает
нужные места и накладывает титры. Нужны Chrome, ffmpeg и Pillow.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "result" / "report.html"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
W, H, VIEW_H, FPS = 1280, 720, 768, 30   # кадр видео; высота окна страницы при ширине 1366
FONT = "C:/Windows/Fonts/segoeui.ttf"
FONT_B = "C:/Windows/Fonts/segoeuib.ttf"


def chrome(args):
    return subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def offsets(tmp):
    """Координаты разделов: копия отчёта со скриптом, который пишет их в атрибут body."""
    js = ("<script>addEventListener('load',()=>{const o={};document.querySelectorAll('section[id],.card')"
          ".forEach((e,i)=>{o[e.id]=Math.round(e.getBoundingClientRect().top"
          "+scrollY)});o.H=document.body.scrollHeight;document.body.setAttribute('data-off',JSON.stringify(o))})"
          "</script></body>")
    page = tmp / "off.html"
    page.write_text(opened(REPORT.read_text(encoding="utf-8")).replace("</body>", js), encoding="utf-8")
    dom = chrome(["--window-size=1366,900", "--virtual-time-budget=3000", "--dump-dom", page.as_uri()])
    raw = re.search(r'data-off="([^"]+)"', dom).group(1).replace("&quot;", '"')
    return json.loads(raw)


def opened(html):
    """Первая карточка раскрыта — её и показываем."""
    return html.replace('<details class="card"', '<details open class="card"', 1)


def font(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def wrap(draw, text, f, width):
    lines, line = [], ""
    for word in text.split():
        test = f"{line} {word}".strip()
        if draw.textlength(test, font=f) > width and line:
            lines.append(line)
            line = word
        else:
            line = test
    return lines + [line]


def caption_png(text, path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(26)
    lines = wrap(d, text, f, W - 120)
    box_h = 30 + 36 * len(lines)
    d.rounded_rectangle((40, H - box_h - 28, W - 40, H - 28), 14, fill=(20, 24, 33, 225))
    for i, line in enumerate(lines):
        d.text((64, H - box_h - 14 + 36 * i), line, font=f, fill="white")
    img.save(path)


def title_png(head, items, path):
    img = Image.new("RGB", (W, H), (246, 246, 243))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, 12, H), fill=(31, 79, 196))
    d.text((90, 110), head, font=font(46, True), fill=(27, 27, 27))
    y = 210
    for item in items:
        for j, line in enumerate(wrap(d, item, font(28), W - 220)):
            if j == 0 and len(items) > 1:
                d.ellipse((92, y + 14, 104, y + 26), fill=(31, 79, 196))
            d.text((126 if len(items) > 1 else 90, y), line, font=font(28), fill=(50, 50, 50))
            y += 40
        y += 22
    img.save(path)


def ffmpeg(args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def page_scene(tall, cap, y0, y1, sec, out):
    move = f"{y0}+({y1}-{y0})*min(1,max(0,(t-1)/{max(sec - 2.5, 0.5)}))"
    ffmpeg(["-loop", "1", "-framerate", str(FPS), "-i", str(tall), "-loop", "1", "-i", str(cap),
            "-filter_complex", f"[0]crop=1366:{VIEW_H}:0:'{move}',scale={W}:{H},setsar=1[p];[p][1]overlay,format=yuv420p",
            "-t", str(sec), "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])


def still_scene(png, sec, out):
    ffmpeg(["-loop", "1", "-framerate", str(FPS), "-i", str(png), "-vf", "format=yuv420p,fade=in:0:12",
            "-t", str(sec), "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])


def main():
    tmp = Path(tempfile.mkdtemp())
    o = offsets(tmp)
    tall = tmp / "tall.png"
    page = tmp / "page.html"
    page.write_text(opened(REPORT.read_text(encoding="utf-8")), encoding="utf-8")
    chrome([f"--window-size=1366,{o['H'] + 40}", f"--screenshot={tall}", page.as_uri()])
    html = REPORT.read_text(encoding="utf-8")
    num = lambda label: re.search(r"<b>(\d+)</b><span>" + label, html).group(1)
    total, passed, rejected = num("моделей проверено"), num("прошли"), num("отсеяны")
    first = min((k for k in o if k not in ("H", "top", "rating", "cards", "rejected", "method")), key=o.get)
    card, rej = o[first], o["rejected"]

    scenes = [
        ("title", ("Радар бизнес-моделей", ["Тестовое задание: система сама находит бизнес-модели в интернете, "
                                            "проверяет по 5 критериям и строит рейтинг."]), 5),
        ("page", (f"Система сама нашла в интернете {total} бизнес-моделей вне СНГ и проверила каждую по пяти "
                  f"критериям: {passed} прошли, {rejected} отсеяны.", 0, 0), 9),
        ("page", ("Сверху три самые перспективные. Балл из 5 — оценка вероятности за 3 месяца запустить тест "
                  "и получить первую оплату.", 330, 330), 8),
        ("page", ("Рейтинг: место, балл и почему модель на этом месте. Кнопка переворачивает порядок «от слабой "
                  "к сильной», клик по строке открывает карточку.", o["rating"] - 30, o["rating"] + 500), 11),
        ("page", ("Карточка: модель и пример компании, на чём зарабатывает, формат выручки, кто клиент, рынок, "
                  "точка отказа, источник со ссылкой и датой.", card - 40, card - 40), 10),
        ("page", ("По каждому критерию — да или нет, уверенность и источник. Зелёная метка — подтверждено "
                  "страницей, серая — вывод ИИ, его стоит перепроверить.", card + 330, card + 780), 11),
        ("page", ("Независимый критик ищет, почему модель не принесёт денег. Второй агент перепроверяет его доводы "
                  "по своим источникам, не видя выводов критика.", card + 1180, card + 1400), 11),
        ("page", ("Отсеянные: красным — критерий, который не пройден. Доставка, платежи, кредиты, медицина не "
                  "проходят «онлайн без лицензии» и «без чужих денег».", rej - 20, rej + 700), 13),
        ("title", ("Как пользоваться", [
            "Отчёт открывается по ссылке в браузере, ничего ставить не нужно.",
            "Новый прогон — кнопка «Run workflow» на GitHub или сам по понедельникам, около 30 минут.",
            "Критерии, веса и рынки поиска — в одном текстовом файле config.yaml, без программирования."]), 11),
        ("title", ("Что работает криво", [
            "Большая часть выводов — мнение ИИ; в отчёте это помечено серой меткой.",
            "Оценки компаний — из прессы, а не из платных баз вроде Crunchbase.",
            "На похожих моделях ИИ бывает непоследователен: OnlyFans отсеян, Fanvue прошёл."]), 11),
        ("title", ("Что дальше", [
            "Раз в неделю — новые модели в Telegram; кнопки «интересно / нет» подстраивают поиск.",
            "Склейка одинаковых моделей в одну карточку с 3–5 компаниями-примерами.",
            "Ваши вводные: бюджет, команда, рынки — тогда рейтинг станет вашим, а не средним."]), 11),
        ("title", ("Что я бы изменил в задаче", [
            "«Аналог от $300 млн» спорит с «первой оплатой за 3 месяца»: крупный лидер — это занятый рынок. "
            "Лучше: лидер есть и видно, какой сегмент он не закрывает.",
            "«Кроме СНГ» — исключаем компании или рынок запуска?",
            "Нужна планка «первой оплаты» и бюджет теста."]), 12),
    ]
    parts = []
    for i, (kind, data, sec) in enumerate(scenes):
        out = tmp / f"s{i:02d}.mp4"
        if kind == "title":
            png = tmp / f"t{i}.png"
            title_png(*data, png)
            still_scene(png, sec, out)
        else:
            cap = tmp / f"c{i}.png"
            caption_png(data[0], cap)
            page_scene(tall, cap, max(0, data[1]), min(data[2], o["H"] - VIEW_H), sec, out)
        parts.append(out)
    lst = tmp / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(ROOT / "screencast.mp4")])
    shutil.rmtree(tmp, ignore_errors=True)
    print(f"screencast.mp4: {sum(s for *_, s in scenes)} с")


if __name__ == "__main__":
    sys.exit(main())
