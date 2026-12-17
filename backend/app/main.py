from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router
from app.core.config import settings

app = FastAPI(title="Botton Studio API", version=settings.version)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"] ,
)
app.include_router(router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    messages = {
        "missing": "Campo obrigatório.",
        "greater_than": "O valor precisa ser maior que zero.",
        "greater_than_equal": "O valor está abaixo do mínimo permitido.",
        "less_than_equal": "O valor excede o limite permitido.",
        "string_too_short": "O texto informado é curto demais.",
        "string_too_long": "O texto excede o limite permitido.",
        "literal_error": "Escolha uma opção válida.",
        "int_parsing": "Informe um número inteiro válido.",
        "float_parsing": "Informe um número válido.",
        "too_short": "Adicione ao menos uma arte.",
    }
    errors = [
        {
            "loc": error.get("loc", []),
            "msg": str(error.get("ctx", {}).get("error")) if isinstance(error.get("ctx", {}).get("error"), ValueError)
            else messages.get(error.get("type", ""), "Valor inválido."),
            "type": error.get("type", "value_error"),
        }
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors, "message": "Dados inválidos."})


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=500, content={"message": "Ocorreu um erro interno."})
