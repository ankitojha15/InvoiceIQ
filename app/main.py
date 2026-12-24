from fastapi import FastAPI

app = FastAPI(
    title = "InvoiceIQ",
    description = "AI-Powered invoice processing and reconciliation",
    version = "1.0.0"
)

@app.get("/health")
def health_check():
    return {"status":"Healthy",
            "service": "InvoiceIQ"}
