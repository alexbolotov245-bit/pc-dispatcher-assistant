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


def classify_for_worker(text, name, phrase):
    label=classify(text)
    if label in ("no","repeat"): return label
    if re.search(r"\b(я\s+)?не\s+(буду|пойду|вышел|вышла|приеду|приду)\b", text.lower()) and not re.search(r"\b(да|но|нет)\b",text.lower()):
        return "no"
    def words(s): return re.findall(r"[а-яa-z]+",s.lower().replace("ё","е"))
    spoken=words(text)
    target=words(phrase)
    surname=words(name)
    if surname and target and all(w in spoken for w in surname):
        for i in range(len(spoken)-len(target)+1):
            if spoken[i:i+len(target)]==target and not any(w in spoken for w in ("нет","не")):
                return "yes"
    return "unclear"
