from fastapi import FastAPI, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional

app = FastAPI()

# Define Pydantic models for input validation
class CustomerRequest(BaseModel):
    customer_id: str = Field(..., min_length=8, max_length=8)
    action: str = Field(..., min_length=1, max_length=1)

class DelinquencyRequest(BaseModel):
    account_id: str = Field(..., min_length=8, max_length=8)
    action: str = Field(..., min_length=1, max_length=1)

# Define session state
customer_session = CustomerSession()
browse_session = BrowseSession()

# Define the PostgreSQLModernization class (simplified for demonstration)
class PostgreSQLModernization:
    def __init__(self):
        pass

    async def customer(self, session, key, customer_id="", **fields):
        # Simplified logic for demonstration
        if key == "Enter":
            return {"message": "Customer found", "data": {"customer_id": customer_id}}
        return {"message": "Customer not found", "data": {}}

    async def browse(self, session, key, account_id=""):
        # Simplified logic for demonstration
        if key == "Enter":
            return {"message": "Account found", "data": {"account_id": account_id}}
        return {"message": "Account not found", "data": {}}

# Create an instance of PostgreSQLModernization
db = PostgreSQLModernization()

# Define FastAPI endpoints
@app.post("/customer/")
async def customer_endpoint(request: CustomerRequest):
    global customer_session
    response = await db.customer(customer_session, request.action, request.customer_id)
    return response

@app.post("/browse/")
async def browse_endpoint(request: DelinquencyRequest):
    global browse_session
    response = await db.browse(browse_session, request.action, request.account_id)
    return response

# Define health check endpoint
@app.get("/health/")
async def health_check():
    return {"status": "healthy"}
