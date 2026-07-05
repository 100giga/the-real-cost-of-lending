#!/usr/bin/env python3
"""
WhatsApp CLI Chatbot Mock
An interactive command-line interface that simulates a WhatsApp chat bubble UI,
routing messages to the SmartLend backend engine.
"""

import argparse
import datetime
import json
import os
import sys
import urllib.request
import urllib.parse
import urllib.error

# Color Constants
GREEN = "\033[92m"
LIGHT_GREEN = "\033[38;5;120m"
DARK_GREEN = "\033[38;5;34m"
CYAN = "\033[96m"
WHITE = "\033[97m"
GRAY = "\033[90m"
LIGHT_GRAY = "\033[37m"
RESET = "\033[0m"
BOLD = "\033[1m"
UNDERLINE = "\033[4m"
RED = "\033[91m"
YELLOW = "\033[93m"

def clean_terminal():
    os.system('cls' if os.name == 'nt' else 'clear')

def get_timestamp():
    return datetime.datetime.now().strftime("%Y-%m-%d %I:%M %p")

def format_timestamp(ts_str):
    if not ts_str:
        return get_timestamp()
    try:
        clean_ts = ts_str
        if clean_ts.endswith("Z"):
            clean_ts = clean_ts[:-1]
        dt = None
        try:
            dt = datetime.datetime.fromisoformat(clean_ts)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S"):
                try:
                    dt = datetime.datetime.strptime(clean_ts, fmt)
                    break
                except ValueError:
                    continue
        if dt:
            return dt.strftime("%Y-%m-%d %I:%M %p")
    except Exception:
        pass
    return ts_str

def print_bubble(sender, text, is_user=False, timestamp=None, double_tick=False):
    if not timestamp:
        timestamp = get_timestamp()
    
    # Calculate box width
    max_line_length = 50
    words = text.split()
    lines = []
    current_line = []
    
    for word in words:
        if len(" ".join(current_line + [word])) <= max_line_length:
            current_line.append(word)
        else:
            if current_line:
                lines.append(" ".join(current_line))
            current_line = [word]
    if current_line:
        lines.append(" ".join(current_line))
        
    if not lines:
        lines = [""]
        
    width = max(len(line) for line in lines)
    width = max(width, len(sender) + 2)
    # Ensure there is enough space for timestamp and tick at the bottom right
    tick_str = " ✓✓" if double_tick else ""
    meta_str = f"{timestamp}{tick_str}"
    width = max(width, len(meta_str) + 4)
    
    # Set colors
    border_color = CYAN if is_user else GREEN
    text_color = WHITE if is_user else LIGHT_GRAY
    sender_color = CYAN if is_user else LIGHT_GREEN
    
    # Print bubble
    print(border_color + "  ╭" + "─" * (width + 2) + "╮" + RESET)
    print(border_color + "  │ " + sender_color + BOLD + sender.ljust(width) + RESET + border_color + " │" + RESET)
    for line in lines:
        print(border_color + "  │ " + text_color + line.ljust(width) + RESET + border_color + " │" + RESET)
    
    # Timestamp line at the bottom right of the bubble
    meta_line = meta_str.rjust(width)
    print(border_color + "  │ " + GRAY + meta_line + RESET + border_color + " │" + RESET)
    print(border_color + "  ╰" + "─" * (width + 2) + "╯" + RESET)

class WhatsAppChatbotCLI:
    def __init__(self, engine_url, user_id, language, use_webhook=False):
        self.engine_url = engine_url.rstrip('/')
        self.user_id = user_id
        self.language = language
        self.use_webhook = use_webhook
        
    def check_engine_health(self):
        url = f"{self.engine_url}/health"
        try:
            req = urllib.request.Request(url, method='GET')
            with urllib.request.urlopen(req, timeout=3) as response:
                data = json.loads(response.read().decode('utf-8'))
                return data.get("status") == "ok", data
        except Exception as e:
            return False, str(e)

    def fetch_chat_history(self):
        url = f"{self.engine_url}/api/v1/agent/history/{urllib.parse.quote(self.user_id)}"
        try:
            req = urllib.request.Request(url, method='GET')
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode('utf-8'))
                return data.get("history", [])
        except Exception:
            return []

    def display_chat_history(self):
        if self.use_webhook:
            return
        history = self.fetch_chat_history()
        if not history:
            return
        
        print(GRAY + "─── Resuming Chat History ───" + RESET)
        for msg in history:
            sender = msg.get("sender", "user")
            text = msg.get("text", "")
            ts_str = msg.get("timestamp", "")
            
            ts_str = format_timestamp(ts_str)
                
            if sender == "user":
                print_bubble("You", text, is_user=True, timestamp=ts_str, double_tick=True)
            else:
                intent = msg.get("intent", "unknown")
                sender_name = "SmartLend"
                if intent != "unknown":
                    sender_name += f" ({intent})"
                print_bubble(sender_name, text, is_user=False, timestamp=ts_str)
                
        print(GRAY + "─── End of Chat History ───" + RESET)
        print()

    def fetch_loans(self):
        url = f"{self.engine_url}/api/v1/loans/{urllib.parse.quote(self.user_id)}"
        try:
            req = urllib.request.Request(url, method='GET')
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode('utf-8'))
                return data
        except Exception as e:
            print(f"{RED}Error fetching loans: {str(e)}{RESET}")
            return {}

    def display_loans(self):
        data = self.fetch_loans()
        loans = data.get("loans", [])
        if not loans:
            print(YELLOW + "\nNo active loans found mapped to your phone number.\n" + RESET)
            return

        print(GREEN + BOLD + f"\n--- ACTIVE LOANS FOR {self.user_id} ---" + RESET)
        
        # Build headers
        h_lender = "Lender"
        h_principal = "Principal"
        h_rate = "Rate (%)"
        h_emi = "EMI"
        h_paid_cnt = "EMIs Paid"
        h_paid_amt = "Paid So Far"
        h_rem_amt = "Remaining"
        h_due = "Due Day"
        
        # Find column widths
        w_lender = 20
        w_principal = 14
        w_rate = 10
        w_emi = 12
        w_paid_cnt = 11
        w_paid_amt = 14
        w_rem_amt = 14
        w_due = 10
        
        # Print table header
        print(GRAY + f"┌{'─'*w_lender}┬{'─'*w_principal}┬{'─'*w_rate}┬{'─'*w_emi}┬{'─'*w_paid_cnt}┬{'─'*w_paid_amt}┬{'─'*w_rem_amt}┬{'─'*w_due}┐" + RESET)
        print(GRAY + f"│" + WHITE + BOLD + f" {h_lender.ljust(w_lender-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_principal.ljust(w_principal-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_rate.ljust(w_rate-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_emi.ljust(w_emi-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_paid_cnt.ljust(w_paid_cnt-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_paid_amt.ljust(w_paid_amt-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_rem_amt.ljust(w_rem_amt-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_due.ljust(w_due-1)}" + GRAY + f"│" + RESET)
        print(GRAY + f"├{'─'*w_lender}┼{'─'*w_principal}┼{'─'*w_rate}┼{'─'*w_emi}┼{'─'*w_paid_cnt}┼{'─'*w_paid_amt}┼{'─'*w_rem_amt}┼{'─'*w_due}┤" + RESET)
        
        for loan in loans:
            lender = loan.get("lender_name") or "Unknown"
            principal = float(loan.get("principal", 0.0))
            rate = float(loan.get("interest_rate_percent", 0.0))
            emi = float(loan.get("emi_amount", 0.0))
            emis_paid = int(loan.get("emis_paid", 0))
            tenure = int(loan.get("tenure_months", 0))
            total_amount_paid = float(loan.get("total_amount_paid", 0.0))
            amount_remaining = float(loan.get("amount_remaining", 0.0))
            due = int(loan.get("emi_payment_day", 1))
            status = loan.get("status", "active")
            
            # Truncate lender if too long
            if len(lender) > w_lender - 2:
                lender = lender[:w_lender - 5] + "..."
                
            principal_str = f"₹{principal:,.2f}"
            rate_str = f"{rate:.2f}%"
            emi_str = f"₹{emi:,.2f}"
            paid_cnt_str = f"{emis_paid}/{tenure}"
            paid_amt_str = f"₹{total_amount_paid:,.2f}"
            rem_amt_str = f"₹{amount_remaining:,.2f}"
            due_str = f"Day {due}"
            
            # Color row green if paid off
            row_color = GREEN if status == "paid_off" else RESET
            
            print(GRAY + f"│" + row_color + f" {lender.ljust(w_lender-1)}" + GRAY + f"│" + row_color + f" {principal_str.ljust(w_principal-1)}" + GRAY + f"│" + row_color + f" {rate_str.ljust(w_rate-1)}" + GRAY + f"│" + row_color + f" {emi_str.ljust(w_emi-1)}" + GRAY + f"│" + row_color + f" {paid_cnt_str.ljust(w_paid_cnt-1)}" + GRAY + f"│" + row_color + f" {paid_amt_str.ljust(w_paid_amt-1)}" + GRAY + f"│" + row_color + f" {rem_amt_str.ljust(w_rem_amt-1)}" + GRAY + f"│" + row_color + f" {due_str.ljust(w_due-1)}" + GRAY + f"│" + RESET)
            
        print(GRAY + f"└{'─'*w_lender}┴{'─'*w_principal}┴{'─'*w_rate}┴{'─'*w_emi}┴{'─'*w_paid_cnt}┴{'─'*w_paid_amt}┴{'─'*w_rem_amt}┴{'─'*w_due}┘" + RESET)
        total_dashes = w_lender + w_principal + w_rate + w_emi + w_paid_cnt + w_paid_amt + w_rem_amt + w_due + 9
        print(GREEN + "-" * total_dashes + RESET + "\n")

    def fetch_commitments(self):
        url = f"{self.engine_url}/api/v1/commitments/{urllib.parse.quote(self.user_id)}"
        try:
            req = urllib.request.Request(url, method='GET')
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode('utf-8'))
                return data
        except Exception as e:
            print(f"{RED}Error fetching commitments: {str(e)}{RESET}")
            return {}

    def display_commitments(self):
        data = self.fetch_commitments()
        commitments = data.get("commitments", [])
        if not commitments:
            print(YELLOW + "\nNo active recurring commitments found mapped to your phone number.\n" + RESET)
            return

        print(GREEN + BOLD + f"\n--- RECURRING COMMITMENTS FOR {self.user_id} ---" + RESET)
        
        # Build headers
        h_name = "Commitment Name"
        h_amount = "Amount"
        h_due = "Due Day"
        h_status = "Status"
        
        # Column widths
        w_name = 25
        w_amount = 14
        w_due = 10
        w_status = 12
        
        # Print table header
        print(GRAY + f"┌{'─'*w_name}┬{'─'*w_amount}┬{'─'*w_due}┬{'─'*w_status}┐" + RESET)
        print(GRAY + f"│" + WHITE + BOLD + f" {h_name.ljust(w_name-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_amount.ljust(w_amount-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_due.ljust(w_due-1)}" + GRAY + f"│" + WHITE + BOLD + f" {h_status.ljust(w_status-1)}" + GRAY + f"│" + RESET)
        print(GRAY + f"├{'─'*w_name}┼{'─'*w_amount}┼{'─'*w_due}┼{'─'*w_status}┤" + RESET)
        
        for comm in commitments:
            name = comm.get("name") or "Unknown"
            amount = float(comm.get("amount", 0.0))
            due = int(comm.get("due_day", 1))
            status = comm.get("status", "active")
            
            if len(name) > w_name - 2:
                name = name[:w_name - 5] + "..."
                
            amount_str = f"₹{amount:,.2f}"
            due_str = f"Day {due}"
            status_str = status.upper()
            
            # Color active vs cancelled/inactive
            row_color = GREEN if status == "active" else RED
            
            print(GRAY + f"│" + RESET + f" {name.ljust(w_name-1)}" + GRAY + f"│" + RESET + f" {amount_str.ljust(w_amount-1)}" + GRAY + f"│" + RESET + f" {due_str.ljust(w_due-1)}" + GRAY + f"│" + row_color + f" {status_str.ljust(w_status-1)}" + GRAY + f"│" + RESET)
            
        print(GRAY + f"└{'─'*w_name}┴{'─'*w_amount}┴{'─'*w_due}┴{'─'*w_status}┘" + RESET)
        total_dashes = w_name + w_amount + w_due + w_status + 5
        print(GREEN + "-" * total_dashes + RESET + "\n")


    def fetch_ledger_entries(self, limit=None, date=None, month=None, year=None):
        params = {}
        if limit is not None:
            params["limit"] = limit
        if date is not None:
            params["date"] = date
        if month is not None:
            params["month"] = month
        if year is not None:
            params["year"] = year
            
        qs = ""
        if params:
            qs = "?" + urllib.parse.urlencode(params)
            
        url = f"{self.engine_url}/api/v1/ledger/{urllib.parse.quote(self.user_id)}{qs}"
        try:
            req = urllib.request.Request(url, method='GET')
            with urllib.request.urlopen(req, timeout=5) as response:
                data = json.loads(response.read().decode('utf-8'))
                return data
        except Exception as e:
            print(f"{RED}Error fetching ledger entries: {str(e)}{RESET}")
            return {}

    def display_ledger(self, limit=None, date=None, month=None, year=None):
        data = self.fetch_ledger_entries(limit=limit, date=date, month=month, year=year)
        entries = data.get("ledger", [])
        totals = data.get("totals", {})
        if not entries:
            print(YELLOW + "\nNo transactions found in your ledger yet.\n" + RESET)
            return

        # Separate into realized vs upcoming
        realized = []
        upcoming = []
        for entry in entries:
            e_type = entry.get("type", "unknown").upper()
            if e_type in ("INCOME", "EXPENSE"):
                realized.append(entry)
            elif e_type in ("UPCOMING_EXPENSE", "UPCOMING"):
                upcoming.append(entry)

        # Find column widths
        w_time = 22
        w_type = 9
        w_amt = 10
        w_cat = 15
        w_comment = 30

        # Draw Table 1: Realized Transactions
        if realized:
            print(GREEN + BOLD + f"\n--- REALIZED TRANSACTIONS FOR {self.user_id} ---" + RESET)
            header_time = "Timestamp"
            header_type = "Type"
            header_amt = "Amount"
            header_cat = "Category"
            header_comment = "Comment"
            print(GRAY + f"┌{'─'*w_time}┬{'─'*w_type}┬{'─'*w_amt}┬{'─'*w_cat}┬{'─'*w_comment}┐" + RESET)
            print(GRAY + f"│" + WHITE + BOLD + f" {header_time.ljust(w_time-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_type.ljust(w_type-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_amt.ljust(w_amt-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_cat.ljust(w_cat-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_comment.ljust(w_comment-1)}" + GRAY + f"│" + RESET)
            print(GRAY + f"├{'─'*w_time}┼{'─'*w_type}┼{'─'*w_amt}┼{'─'*w_cat}┼{'─'*w_comment}┤" + RESET)
            for entry in realized:
                e_type = entry.get("type", "unknown").upper()
                amt = float(entry.get("amount", 0.0))
                cat = entry.get("category") or "General"
                comment = entry.get("comment") or ""
                ts = entry.get("timestamp") or ""
                ts = format_timestamp(ts)[:w_time-1]
                if e_type == "INCOME":
                    type_color = GREEN
                    display_type = "INCOME"
                else:
                    type_color = RED
                    display_type = "EXPENSE"
                if len(comment) > w_comment - 2:
                    comment = comment[:w_comment - 5] + "..."
                type_str = f"{type_color}{display_type.ljust(w_type-1)}{RESET}"
                amt_str = f"₹{amt:.2f}"
                print(GRAY + f"│" + RESET + f" {ts.ljust(w_time-1)}" + GRAY + f"│" + RESET + f" {type_str}" + GRAY + f"│" + RESET + f" {amt_str.ljust(w_amt-1)}" + GRAY + f"│" + RESET + f" {cat.ljust(w_cat-1)}" + GRAY + f"│" + RESET + f" {comment.ljust(w_comment-1)}" + GRAY + f"│" + RESET)
            print(GRAY + f"└{'─'*w_time}┴{'─'*w_type}┴{'─'*w_amt}┴{'─'*w_cat}┴{'─'*w_comment}┘" + RESET)
        else:
            print(YELLOW + "\nNo realized transactions found.\n" + RESET)

        # Draw Table 2: Upcoming Commitments
        if upcoming:
            print(GREEN + BOLD + f"\n--- UPCOMING COMMITMENTS & OBLIGATIONS FOR {self.user_id} ---" + RESET)
            header_time = "Expected Date"
            header_type = "Type"
            header_amt = "Amount"
            header_cat = "Category"
            header_comment = "Comment"
            print(GRAY + f"┌{'─'*w_time}┬{'─'*w_type}┬{'─'*w_amt}┬{'─'*w_cat}┬{'─'*w_comment}┐" + RESET)
            print(GRAY + f"│" + WHITE + BOLD + f" {header_time.ljust(w_time-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_type.ljust(w_type-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_amt.ljust(w_amt-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_cat.ljust(w_cat-1)}" + GRAY + f"│" + WHITE + BOLD + f" {header_comment.ljust(w_comment-1)}" + GRAY + f"│" + RESET)
            print(GRAY + f"├{'─'*w_time}┼{'─'*w_type}┼{'─'*w_amt}┼{'─'*w_cat}┼{'─'*w_comment}┤" + RESET)
            for entry in upcoming:
                amt = float(entry.get("amount", 0.0))
                cat = entry.get("category") or "General"
                comment = entry.get("comment") or ""
                ts = entry.get("timestamp") or ""
                ts = format_timestamp(ts)[:w_time-1]
                type_color = YELLOW
                display_type = "UPCOMING"
                if len(comment) > w_comment - 2:
                    comment = comment[:w_comment - 5] + "..."
                type_str = f"{type_color}{display_type.ljust(w_type-1)}{RESET}"
                amt_str = f"₹{amt:.2f}"
                print(GRAY + f"│" + RESET + f" {ts.ljust(w_time-1)}" + GRAY + f"│" + RESET + f" {type_str}" + GRAY + f"│" + RESET + f" {amt_str.ljust(w_amt-1)}" + GRAY + f"│" + RESET + f" {cat.ljust(w_cat-1)}" + GRAY + f"│" + RESET + f" {comment.ljust(w_comment-1)}" + GRAY + f"│" + RESET)
            print(GRAY + f"└{'─'*w_time}┴{'─'*w_type}┴{'─'*w_amt}┴{'─'*w_cat}┴{'─'*w_comment}┘" + RESET)

        # Print consolidated summary
        if totals:
            total_income_all = totals.get("income", 0.0)
            total_expense_all = totals.get("expense", 0.0)
            balance_all = totals.get("balance", 0.0)
            upcoming_emi = totals.get("upcoming_emi", 0.0)
            upcoming_commitment = totals.get("upcoming_commitment", 0.0)
            upcoming_total = totals.get("upcoming_total", 0.0)
        else:
            total_income_all = sum(float(e.get("amount", 0.0)) for e in realized if e.get("type", "").upper() == "INCOME")
            total_expense_all = sum(float(e.get("amount", 0.0)) for e in realized if e.get("type", "").upper() == "EXPENSE")
            balance_all = total_income_all - total_expense_all
            upcoming_emi = sum(float(e.get("amount", 0.0)) for e in upcoming if "EMI" in (e.get("category") or ""))
            upcoming_commitment = sum(float(e.get("amount", 0.0)) for e in upcoming if "EMI" not in (e.get("category") or ""))
            upcoming_total = upcoming_emi + upcoming_commitment

        balance_color = GREEN if balance_all >= 0 else RED
        print(GREEN + BOLD + f"\n=== SUMMARY FOR {self.user_id} ===" + RESET)
        print(GRAY + f" Total Income:          " + GREEN + BOLD + f"₹{total_income_all:.2f}" + RESET)
        print(GRAY + f" Total Expense:         " + RED + BOLD + f"₹{total_expense_all:.2f}" + RESET)
        print(GRAY + f" Balance:               " + balance_color + BOLD + f"₹{balance_all:.2f}" + RESET)
        print(GRAY + f" Upcoming EMIs:         " + YELLOW + BOLD + f"₹{upcoming_emi:.2f}" + RESET)
        print(GRAY + f" Upcoming Commitments:  " + YELLOW + BOLD + f"₹{upcoming_commitment:.2f}" + RESET)
        print(GRAY + f" Total Upcoming Obligations: " + YELLOW + BOLD + f"₹{upcoming_total:.2f}" + RESET)
        print(GREEN + "=================================" + RESET + "\n")


    def send_message_to_engine(self, message):
        if self.use_webhook:
            # Match the WhatsApp webhook schema
            url = f"{self.engine_url}/api/v1/whatsapp/webhook"
            payload = {
                "from": self.user_id,
                "message_type": "text",
                "text": message
            }
        else:
            # Match the direct agent endpoint
            url = f"{self.engine_url}/api/v1/agent/text"
            payload = {
                "user_id": self.user_id,
                "language": self.language,
                "message": message
            }
            
        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(
            url, 
            data=data, 
            headers={'Content-Type': 'application/json'},
            method='POST'
        )
        
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                return json.loads(response.read().decode('utf-8')), None
        except urllib.error.HTTPError as e:
            try:
                err_data = json.loads(e.read().decode('utf-8'))
                return None, f"HTTP Error {e.code}: {err_data}"
            except Exception:
                return None, f"HTTP Error {e.code}: {e.reason}"
        except urllib.error.URLError as e:
            return None, f"Connection Error: {e.reason}"
        except Exception as e:
            return None, f"Unexpected Error: {str(e)}"

    def show_banner(self):
        print(GREEN + "==========================================================" + RESET)
        print(GREEN + "  🟩  " + BOLD + "WHATSAPP BUSINESS CHATBOT MOCK" + RESET + GREEN + "  🟩" + RESET)
        print(GREEN + "==========================================================" + RESET)
        print(GRAY + f" Engine URL:   {WHITE}{self.engine_url}" + RESET)
        print(GRAY + f" User Phone:  {WHITE}{self.user_id}" + RESET)
        print(GRAY + f" Language:    {WHITE}{self.language}" + RESET)
        print(GRAY + f" Routing:     {WHITE}{'Webhook (POST /api/v1/whatsapp/webhook)' if self.use_webhook else 'Agent API (POST /api/v1/agent/text)'}" + RESET)
        print(GREEN + "----------------------------------------------------------" + RESET)
        print(YELLOW + " System: Type your message and press Enter." + RESET)
        print(YELLOW + " Special Commands: " + RESET)
        print(YELLOW + "   /phone <num> - Quick switch user phone number" + RESET)
        print(YELLOW + "   /ledger      - View account ledger (income & expenditure)" + RESET)
        print(YELLOW + "   /loans       - View active loans table" + RESET)
        print(YELLOW + "   /commitments - View active recurring commitments" + RESET)
        print(YELLOW + "   /status      - Check engine health status" + RESET)
        print(YELLOW + "   /settings    - Change config menu" + RESET)
        print(YELLOW + "   /clear       - Clear chat screen" + RESET)
        print(YELLOW + "   /exit        - Close chatbot session" + RESET)
        print(GREEN + "==========================================================" + RESET)
        print()

    def run_settings_menu(self):
        print(BOLD + "\n--- Settings ---\n" + RESET)
        print(f"1. Change Engine URL (Current: {self.engine_url})")
        print(f"2. Change User Phone (Current: {self.user_id})")
        print(f"3. Change Language (Current: {self.language})")
        print(f"4. Change Endpoint Mode (Current: {'Webhook' if self.use_webhook else 'Agent API'})")
        print("5. Back to chat")
        
        choice = input("\nEnter choice (1-5): ").strip()
        if choice == "1":
            new_url = input(f"Enter new Engine URL [{self.engine_url}]: ").strip()
            if new_url:
                self.engine_url = new_url.rstrip('/')
                print(f"{GREEN}Engine URL updated to: {self.engine_url}{RESET}")
        elif choice == "2":
            new_phone = input(f"Enter new User Phone [{self.user_id}]: ").strip()
            if new_phone:
                self.user_id = new_phone
                print(f"{GREEN}User Phone updated to: {self.user_id}{RESET}")
        elif choice == "3":
            new_lang = input(f"Enter new Language [{self.language}]: ").strip()
            if new_lang:
                self.language = new_lang
                print(f"{GREEN}Language updated to: {self.language}{RESET}")
        elif choice == "4":
            print("\nSelect routing mode:")
            print("1. Direct Agent API (returns real responses)")
            print("2. WhatsApp Webhook (simulates Meta webhook endpoint)")
            mode_choice = input("Enter mode choice (1-2): ").strip()
            if mode_choice == "1":
                self.use_webhook = False
                print(f"{GREEN}Routing set to Direct Agent API.{RESET}")
            elif mode_choice == "2":
                self.use_webhook = True
                print(f"{GREEN}Routing set to WhatsApp Webhook.{RESET}")
        elif choice == "5" or not choice:
            return
        else:
            print(f"{RED}Invalid option!{RESET}")
        
        input("\nPress Enter to return to chat...")
        clean_terminal()
        self.show_banner()

    def start(self):
        clean_terminal()
        self.show_banner()
        
        # Verify connection status on startup
        is_ok, status_data = self.check_engine_health()
        if is_ok:
            print(GREEN + f"[System] Connected to SmartLend Engine. Status: {status_data.get('status', 'running')}" + RESET + "\n")
            self.display_chat_history()
        else:
            print(YELLOW + f"[System WARNING] Could not reach SmartLend Engine at {self.engine_url}. Make sure uvicorn is running!" + RESET)
            print(GRAY + f"Details: {status_data}" + RESET + "\n")
            
        while True:
            try:
                user_input = input(CYAN + BOLD + "You: " + RESET).strip()
            except (KeyboardInterrupt, EOFError):
                print(GREEN + "\nGoodbye!" + RESET)
                break
                
            if not user_input:
                continue
                
            if user_input.startswith("/"):
                parts = user_input.split(maxsplit=1)
                cmd = parts[0].lower()
                
                if cmd in ("/exit", "/quit"):
                    print(GREEN + "Closing chat session. Goodbye!" + RESET)
                    break
                elif cmd == "/clear":
                    clean_terminal()
                    self.show_banner()
                    continue
                elif cmd == "/status":
                    print(GRAY + "Checking engine connection..." + RESET)
                    is_ok, data = self.check_engine_health()
                    if is_ok:
                        print(GREEN + f"Engine is online! Health status details: {data}" + RESET)
                    else:
                        print(RED + f"Engine offline or unreachable! Error: {data}" + RESET)
                    print()
                    continue
                elif cmd == "/phone":
                    if len(parts) < 2:
                        print(RED + "Usage: /phone <new_phone_number>" + RESET)
                        continue
                    new_phone = parts[1].strip()
                    self.user_id = new_phone
                    print(GREEN + f"[System] Switched active user to: {self.user_id}" + RESET)
                    self.display_chat_history()
                    continue
                elif cmd == "/ledger":
                    self.display_ledger()
                    continue
                elif cmd == "/loans":
                    self.display_loans()
                    continue
                elif cmd == "/commitments":
                    self.display_commitments()
                    continue
                elif cmd == "/settings":
                    self.run_settings_menu()
                    continue
                elif cmd in ("/help", "/?"):
                    print(YELLOW + "\nAvailable Commands:")
                    print("  /phone <num> - Quick switch user phone number")
                    print("  /ledger      - View account ledger (income & expenditure)")
                    print("  /loans       - View active loans table")
                    print("  /commitments - View active recurring commitments")
                    print("  /status      - Check engine health status")
                    print("  /settings    - Modify configurations")
                    print("  /clear       - Clear screen")
                    print("  /exit        - Quit the application\n" + RESET)
                    continue
                else:
                    print(RED + f"Unknown command: {cmd}. Type /help for assistance." + RESET)
                    continue


            # Print user message in WhatsApp format
            print_bubble("You", user_input, is_user=True, double_tick=True)
            
            # Print typing indicator
            print(GRAY + "SmartLend is typing..." + RESET, end="\r")
            
            # Send message to API
            response_data, err = self.send_message_to_engine(user_input)
            
            # Clear typing indicator
            sys.stdout.write("\033[K")
            
            if err:
                print(RED + f"Error contacting Engine: {err}" + RESET)
                print(YELLOW + "Make sure your backend engine is running." + RESET + "\n")
            else:
                if self.use_webhook:
                    # Webhook structure response
                    status = response_data.get("status", "received")
                    msg = response_data.get("message", "")
                    content = f"[Webhook Received]\nStatus: {status}\nMessage: {msg}"
                    print_bubble("SmartLend (Webhook)", content, is_user=False)
                else:
                    # Agent API response
                    content = response_data.get("response", "")
                    intent = response_data.get("intent", "unknown")
                    skills = ", ".join(response_data.get("suggested_skills", []))
                    
                    sender_name = "SmartLend"
                    if intent != "unknown":
                        sender_name += f" ({intent})"
                        
                    print_bubble(sender_name, content, is_user=False)
                    if skills:
                        print(GRAY + f"  Suggested Skills: {skills}" + RESET)
                    
                    llm_fallback = response_data.get("llm_fallback", False)
                    status_indicator = f"{YELLOW}FALLBACK (Static Heuristics){RESET}" if llm_fallback else f"{GREEN}ACTIVE (Gemini API){RESET}"
                    print(GRAY + f"  Gemini API Health: {status_indicator}" + RESET)
                    if intent == "view_ledger":
                        ledger_params = response_data.get("ledger_params") or {}
                        self.display_ledger(**ledger_params)
                    elif intent == "view_loans":
                        self.display_loans()
                    elif intent == "view_commitments":
                        self.display_commitments()
                print()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WhatsApp Chatbot CLI Client")
    parser.add_argument("--url", default="http://localhost:8090", help="SmartLend Engine URL (default: http://localhost:8090)")
    parser.add_argument("--user-id", default=None, help="Mock user phone number (asks dynamically if omitted)")
    parser.add_argument("--lang", default="en", help="Language code (default: en)")
    parser.add_argument("--webhook", action="store_true", help="Start in Webhook routing mode instead of Agent mode")
    
    args = parser.parse_args()
    
    user_id = args.user_id
    if not user_id:
        try:
            print(GREEN + "==========================================================" + RESET)
            user_id = input(CYAN + BOLD + "Enter your WhatsApp Phone Number: " + RESET).strip()
            if not user_id:
                user_id = "+1234567890"
        except (KeyboardInterrupt, EOFError):
            print("\nGoodbye!")
            sys.exit(0)
            
    cli = WhatsAppChatbotCLI(
        engine_url=args.url,
        user_id=user_id,
        language=args.lang,
        use_webhook=args.webhook
    )
    
    cli.start()
