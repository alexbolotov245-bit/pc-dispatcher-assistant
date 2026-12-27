from fastapi import FastAPI
from pydantic import BaseModel
from services import dialogue
from services.dialogue import classify, outcome
from services.tracing import install_trace
app=FastAPI(title="Dialogue policy",version="1.0.0")
install_trace(app)
class Utterance(BaseModel):
    text: str
@app.get("/healthz")
@app.get("/readyz")
def health(): return {"status":"ready"}
@app.post("/api/v1/classify")
def classify_text(body: Utterance):
    label=classify(body.text)
    color,result=outcome(label)
    return {"label":label,"color":color,"result":result}


class PromptRequest(BaseModel):
    phrase: str


class ClarificationRequest(PromptRequest):
    text: str
    message: str = ""


class ClassificationRequest(PromptRequest):
    text: str
    name: str


class OutcomeRequest(BaseModel):
    answer: str


class ScriptRequest(PromptRequest):
    message: str
    scenario: str
    name: str = "Работник"


@app.post("/api/v1/confirmation-prompt")
def prompt(body: PromptRequest):
    return {"value": dialogue.confirmation_prompt(body.phrase)}


@app.post("/api/v1/clarification-reply")
def clarification(body: ClarificationRequest):
    return {"value": dialogue.clarification_reply(body.text, body.phrase, body.message)}


@app.post("/api/v1/classify-for-worker")
def worker_classification(body: ClassificationRequest):
    return {"value": dialogue.classify_for_worker(body.text, body.name, body.phrase)}


@app.post("/api/v1/outcome")
def result(body: OutcomeRequest):
    return {"value": dialogue.outcome(body.answer)}


@app.post("/api/v1/script")
def simulation_script(body: ScriptRequest):
    if body.scenario not in dialogue.SCENARIOS:
        from fastapi import HTTPException
        raise HTTPException(422, "Unknown scenario")
    return {"value": dialogue.script(body.message, body.scenario, body.phrase, body.name)}

