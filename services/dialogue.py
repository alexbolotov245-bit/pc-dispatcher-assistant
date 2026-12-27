"""Pure, versioned dialogue policy. No provider calls."""
import re

PROMPT = "Для подтверждения назовите свою фамилию и скажите: да, я буду."
def confirmation_prompt(phrase):
    return "Для подтверждения назовите свою фамилию и скажите: " + phrase + "."

def clarification_reply(text, phrase, message=""):
    """Keep the operator's scope limited to confirmation of the task."""
    if re.search(r"для\s+чего|зачем|почему|причем|причём|собира\w*|цель", text.lower()):
        if re.search(r"инструктаж",message,re.I):
            intro = "Вас приглашают на инструктаж. Подробности уточните у руководителя. "
        elif re.search(r"совещан|собрани",message,re.I):
            intro = "Речь о совещании или собрании. Подробности уточните у руководителя. "
        else:
            intro = "Цель уточните у руководителя. В сообщении сказано: " + message[:300].strip() + ". "
    elif re.search(r"\b(кто|сколько)\b", text.lower()):
        intro = "Состав участников уточните у руководителя. "
    elif re.search(r"\b(что|где|куда|когда|почему|зачем|случилось|произошло|подробност\w*|руководител\w*)\b", text.lower()):
        intro = "Все подробности вы узнаете у руководителя на месте. "
    else:
        intro = "Я пока не получил подтверждения. "
    return intro + confirmation_prompt(phrase)

SCENARIOS = ["yes", "no", "repeat", "unclear", "silence", "unconnected", "delayed_connection", "disconnect"]

def classify(text):
    t = re.sub(r"[^\w\s]", "", text.lower().replace("ё", "е")).strip()
    if t in ("прошу повторить", "повторите", "повторите пожалуйста"):
        return "repeat"
    if t in ("да", "да понял", "да поняла", "понял", "поняла"):
        return "yes"
    if t in ("нет", "не понял", "не поняла"):
        return "no"
    return "unclear"

def outcome(answer):
    if answer == "yes":
        return "green", "confirmed"
    if answer == "unconnected":
        return "red", "not_connected"
    return "yellow", "negative" if answer == "no" else "unconfirmed"

def script(message, scenario, phrase="Да, я буду", name="Работник"):
    """Timed simulation events. Each event has stable sequence identity."""
    events = []
    def add(at, stage, speaker=None, text=None, result=None):
        events.append(dict(seq=len(events), at=at, stage=stage, speaker=speaker, text=text, result=result))
    add(0, "Дозвон")
    if scenario == "unconnected":
        add(4, "Нет соединения", result="unconnected")
        return events
    add(2, "Соединение")
    add(3, "Сообщение", "Диспетчер", "Здравствуйте! Я AI-помощник диспетчера. " + message + " " + confirmation_prompt(phrase))
    if scenario == "repeat":
        add(6, "Повтор", "Работник", "Прошу повторить")
        add(8, "Сообщение", "Диспетчер", message + " " + confirmation_prompt(phrase))
        add(11, "Подтверждение", "Работник", name + ". " + phrase + ".", "yes")
    elif scenario in ("silence", "disconnect", "delayed_connection"):
        if scenario == "delayed_connection":
            add(12, "Молчание", result="silence")
        else:
            add(12 if scenario == "silence" else 6, "Молчание" if scenario == "silence" else "Обрыв", result=scenario)
    else:
        literal = {"yes":name + ". " + phrase + ".", "no":"Нет", "unclear":"Наверное, позже"}[scenario]
        add(7, "Ответ", "Работник", literal, "yes" if scenario=="yes" else classify(literal))
    return events


def _distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        next_row = [i]
        for j, y in enumerate(b, 1):
            next_row.append(min(next_row[-1] + 1, row[j] + 1, row[j-1] + (x != y)))
        row = next_row
    return row[-1]


def canonical_confirmation(text, name, phrase):
    """Return a corrected affirmative transcript only with a close name match."""
    tokens = list(re.finditer(r"[а-яёa-z]+", text, re.I))
    norm = lambda s: s.lower().replace("ё", "е")
    spoken = [norm(t.group()) for t in tokens]
    surname = re.findall(r"[а-яёa-z]+", norm(name))
    target = re.findall(r"[а-яёa-z]+", norm(phrase))
    if not surname or not target or any(w in spoken for w in ("нет", "не", "если", "возможно")):
        return None
    # Russian ASR sometimes renders the affirmative "да" as "дай".
    comparable = spoken.copy()
    if target[0] == "да":
        comparable = ["да" if w == "дай" else w for w in comparable]
    phrase_positions = [i for i in range(len(comparable)-len(target)+1)
                        if comparable[i:i+len(target)] == target]
    best = None
    for i in range(len(spoken)-len(surname)+1):
        if any(not (i+len(surname) <= p or i >= p+len(target)) for p in phrase_positions):
            continue
        candidate = " ".join(spoken[i:i+len(surname)])
        expected = " ".join(surname)
        similarity = 1 - _distance(candidate, expected) / max(len(candidate), len(expected))
        if similarity >= 0.70 and (best is None or similarity > best[0]):
            best = (similarity, i)
    if not phrase_positions or best is None:
        return None
    return name.strip().rstrip(".,") + ", " + phrase.strip().rstrip(".,!?").lower() + "."


def classify_for_worker(text, name, phrase):
    label=classify(text)
    if label in ("no","repeat"): return label
    refusal = re.search(r"\bне\s+(буду|будет|поеду|пойду|приеду|приду)\b", text.lower())
    explicit_no = re.fullmatch(r"\s*нет[\s.,!?]*", text.lower())
    if (refusal or explicit_no) and not canonical_confirmation(text, name, phrase):
        return "no"
    if canonical_confirmation(text, name, phrase) is not None:
        return "yes"
    return "unclear"
