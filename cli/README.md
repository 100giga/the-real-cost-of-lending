# WhatsApp CLI Chatbot Mock

This directory contains a command-line interface (CLI) application that simulates a WhatsApp chatbot UI. It interacts directly with the SmartLend backend engine.

## Prerequisites

- Python 3.10+ (using standard libraries, no extra installation required)
- A running SmartLend engine instance (by default, running at `http://localhost:8080`)

## Running the Engine

Ensure the backend server is running first:

```bash
# In the repository root directory
python -m venv .venv
source .venv/bin/activate  # Or .venv\Scripts\activate on Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080
```

## Running the Chatbot CLI

Open a new terminal window, activate the virtual environment (if desired), and run the CLI script:

```bash
# To run with default options
python cli/whatsapp_cli.py

# To customize the Engine URL, Sender Phone Number, or Language
python cli/whatsapp_cli.py --url http://localhost:8080 --user-id +919876543210 --lang en

# To run in Webhook mode (POSTing to /api/v1/whatsapp/webhook)
python cli/whatsapp_cli.py --webhook
```

## Interactive Chat Commands

Within the chatbot session, you can use standard messages or type special slash commands:

*   `/status` - Check if the CLI can establish a connection with the SmartLend engine.
*   `/settings` - Open an interactive menu to dynamically change the Engine URL, Sender ID, Language, or routing mode.
*   `/clear` - Clear the screen to clean up chat history.
*   `/exit` or `/quit` - Safely exit the chat session.

## UI Design & Aesthetics

The CLI features:
*   A stylized WhatsApp header.
*   Auto-wrapped chat bubbles with custom left/right alignment (User on the right/cyan, Agent on the left/green).
*   Visual indicators like timestamps and WhatsApp read receipts (`✓✓`).
*   Live loading indicators ("SmartLend is typing...") when awaiting responses from the backend.
