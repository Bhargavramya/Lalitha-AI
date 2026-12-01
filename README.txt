LALITHA - your offline voice assistant (v3.2.0)   (formerly Jarvis)
====================================================================
Free. Runs on this PC. Internet only needed for weather and news.

UPDATE FROM JARVIS
------------------
1. Right-click the old Jarvis icon near the clock > Quit.
2. Extract this zip over your Jarvis folder (Replace the files).
3. Double-click install.bat (quick - it only adds what's new).
Your notes, reminders and history are kept.

LOGO
----
Put your logo as  logo.png  in this folder, then run install.bat again.
It appears inside the glowing button, on the tray icon, the Desktop shortcut and quotations.

NEW IN 3.2 - CONTROL EVERYTHING
-------------------------------
AI screen agent ("take control and ..."), WhatsApp by voice, Wi-Fi/Bluetooth/brightness/dark mode, close and
arrange apps, maps and site searches, Spotify/YouTube Music, move/rename/zip/delete files, send and reply to
Gmail, Google Calendar events.  What to say: CONTROL_EVERYTHING.txt
Office PC from home: files, webcam photos, screen control, clipboard, print, power-cut alerts: AWAY_FROM_PC.txt
File sharing PC <-> Android/Mac (works with your Lalitha Local Share app) and PC <-> iPhone (phone app): FILE_SHARING.txt

NEW IN 3.1 - IRON MAN WIDGET + 30 NEW POWERS
--------------------------------------------
Suit-up startup, mini-HUD ring, quick-action wheel (right-click the reactor), live captions, theme colours,
HUD 2.0 (also on a TV), Telugu voice commands, live translator, call notes, photo search, Instagram posts,
decor ideas, document reader, intruder alert, night watch, diagnostics, emergency protocol, mission mode,
team job sheets, business report, competitor watch, birthday wishes, bill scanner, billing app link,
iPhone PC tab (remote control, find files, camera), Apple Watch, push alerts, away-from-home access.
Echo Show 11: "Alexa, ask my Lalitha ..." + dashboard on the Echo screen - ECHO_SHOW_SETUP.txt
What to say: WHATS_NEW_3_1.txt     iPhone/Watch setup: PHONE_EXTRAS.txt     Billing app: BILLING_API_SPEC.txt
Update: right-click the tray icon > Quit, extract over the folder, run install.bat.

NEW IN 3.0 - JARVIS POWERS + MAC VERSION
----------------------------------------
Conversation mode, proactive alerts, protocols, voice ID, full voice control of the computer, dictation
anywhere, smart home (Tuya/Smart Life + Alexa relay), iPhone message alerts, face recognition greeting and
auto-lock, full-screen HUD, hand gestures, screen watcher.  What to say: JARVIS_POWERS.txt
Setup guides: SMART_HOME_SETUP.txt, PHONE_NOTIFICATIONS_SETUP.txt, MAC_SETUP.txt
Mac: double-click install_mac.command (MacBook Pro M2). PC and Mac can share customers/chats/memory via
"shared_folder" (see MAC_SETUP.txt).

NEW IN 2.6 - NEW VOICE
----------------------
Natural British female neural voice "Cori" (free, offline; downloads ~60 MB once on first start),
with an AI "HUD" sound (digital filter + short echo) and slightly faster speech.
Starts with "All systems online, Bhargav." (change "startup_line" in Settings).
Menu > Voice: Cori / Windows voice, Effect HUD / Clean, Speed Normal / Faster, Test voice.

NEW IN 2.5 - MEMORY ACROSS CHATS
--------------------------------
Lalitha now looks through your OTHER saved chats when you ask something and uses the related parts
("as we discussed on 1 Dec, the Haldi backdrop was Rs 18,500"). A small line shows which chats she used.
She also learns lasting facts from finished chats (rates, suppliers, preferences, people) in the
background when the PC is idle, and uses them in every chat.
Say: "remember that marigold is Rs 450 a kg"  "forget that marigold price"  "undo"  "what do you remember".
Memory tab (PC + iPhone): see, search, add, edit, delete (asks twice, Undo) + switches:
"Learn facts from my chats" and "Use my other chats in replies". All stored on this PC (data\memory.json).
Privacy: if the remembered info has customer/money details, she answers with the offline AI.

NEW IN 2.4 - CLAUDE + LALITHA
-----------------------------
Claude connector: install.bat adds "Lalitha" to the Claude desktop app. Restart Claude, then in any
  Claude chat say e.g. "ask Lalitha for my upcoming events" or "save customer Ravi in Lalitha".
  Tools: find/add customers, events, search/read saved chats, ask Lalitha anything, speak on PC.
  Works while Lalitha is running on this PC (Phone access must stay on - it is on by default).
Ask Claude: say or type "ask Claude <question>" - Claude opens with the question and recent chat
  context filled in (also copied to clipboard). Press send in Claude.
Claude as brain (PAID): Menu > AI: Claude, then add an API key (console.anthropic.com). About 3 paise
  per normal question; stops at USD 2 a month (claude_monthly_limit_usd), then free Gemini/offline.
  Answers show CLAUDE / ONLINE AI / OFFLINE AI. Privacy switch still keeps customers & money offline.

NEW IN 2.3 - SAVED CHATS AND FOLDERS (like Claude)
--------------------------------------------------
Every conversation is saved automatically (data\chats) and never lost when Lalitha restarts.
Chats tab (PC and iPhone): search all chats, + New chat, + Folder, Open, More > Rename / Move to folder /
Pin to top / Archive / Delete (asks twice, Undo 5 s, kept 30 days). Deleting a folder keeps its chats.
Titles are made automatically from your first question - rename anytime.
Voice: "new chat", "open chat about Radisson".

NEW IN 2.2 - FAST ONLINE AI (free)
----------------------------------
When the internet is on, Lalitha can use free Google Gemini: answers in 1-3 seconds instead of 10-30,
screen/bill reading in seconds. No internet or daily free limit used up -> she switches to the offline AI.
Setup: Menu > "Connect free Google AI (Gemini key)" > get a free key at aistudio.google.com/apikey.
Menu > AI: Fast online / Always offline.  Say "stay offline" or "use online AI".
Privacy (Menu): "keep customers and money offline" (default) - questions with customer names, phone
numbers, prices, GST, payments, quotations and your documents always use the offline AI.
Each answer shows ONLINE AI or OFFLINE above it.

NEW IN 2.1
----------
Phone ......... Menu > "Phone access": scan the QR code with your iPhone (same Wi-Fi), enter the PIN,
                then Share > Add to Home Screen. Chat, Customers (Call/WhatsApp) and Events on the phone.
                Works while this PC is on. If Windows asks about the firewall, click Allow.
Backup ........ Automatic every day to Google Drive (if "Google Drive for desktop" is installed),
                otherwise OneDrive. "backup now"  /  Menu > Restore from a backup (asks twice).
Gmail/Calendar  Menu > "Connect Gmail and Google Calendar". Then "check my email",
                "what's on my calendar today" - also in the morning briefing.
Agent ......... "agent: find the Radisson quotation and tell me the total" - plans steps and uses
                tools (files, customers, events, maths, news). Slow on this PC: 2-5 minutes.
Text size ..... Menu > Text size: Small / Normal / Large / Extra large.
Telugu voice .. Free offline Telugu voice is installed by install.bat when available.
Hey Lalitha ... see HEY_LALITHA_TRAINING.txt (free, about 1 hour).

HOW TO TALK
-----------
Say "Hey Jarvis" -> beep -> speak.  (A custom "Hey Lalitha" wake word comes later.)
Or click the glowing button (chat panel), type and press Enter. Ctrl+Space opens it anywhere.
Right-click the glowing button = talk without the wake word.

THINGS TO SAY OR TYPE
---------------------
Customers ..... "save customer Ravi Kumar 98765 43210 Haldi on 12 December at Radisson"
                "find customer Ravi"  "Ravi's number"  "who booked Haldi"  "open customers"
Events ........ "add event Radisson wedding on 23 February at Radisson Blu"
                "how many days to Radisson"  "upcoming events"  "events this week"
Quotation ..... "quotation for Ravi: haldi backdrop 15000, marigold garland 20 at 450 each, with GST"
                (Excel file with your logo, Rs totals, GST and amount in words, saved in
                 Documents\Lalitha Quotations).  Discount: "discount 2000" or "less 10%".
Prices ........ "set the price of marigold garland to 450"  "what is the price of marigold garland"
                Then just say "quotation for Sita: marigold garland 30, stage backdrop 12000".
Briefing ...... "good morning" / "morning briefing" (also automatic at 8:30 am if the PC is on)
Maths & GST ... "18% GST on 25,000"  "remove GST from 11,800"  "15% of 40,000"
                "area 20 by 30 feet at 45 per sq ft"  "250 times 40"   (exact, never guessed)
Copied text ... copy any text (Ctrl+C), then: "fix the copied text"  "shorten the copied text"
                "translate the copied text to Telugu"  "reply to the copied message"
Telugu ........ "Telugu mode on" / "reply in English".  WhatsApp drafts in Telugu: add "in Telugu".
Find files .... "find the Radisson quotation pdf"  "where is my GST bill excel"  "find haldi photos"
Timers ........ "set a timer for 10 minutes"  "10 minute timer for rice"  "how much time is left"
Alarms ........ "set an alarm for 6 am"  "wake me up at 6:30"  "cancel alarm"
Stopwatch ..... "start stopwatch"  "stopwatch time"  "stop stopwatch"
Screenshots ... "take a screenshot"  (Pictures\Lalitha Screenshots)
Text grab ..... "grab text from the screen"  "text from the copied image"  (copied to clipboard)
PC health ..... "system status"  "battery"  "disk space"  "am I online"  (warns when battery/disk low)
Weather/news .. "what's the weather"  "will it rain tomorrow"  "news"  "news about Vizag"
Also .......... open apps/folders/websites, volume, music, lock PC, shutdown timer, notes,
                reminders, WhatsApp replies, read my screen, answers from Documents\Lalitha Docs.

CHAT PANEL
----------
Tabs: Chat | Customers | Events.  Customers: search, + Add, Call, WhatsApp, Edit, Delete.
Delete always asks twice ("Yes, delete" is a separate red button) and offers Undo for 5 seconds.
Deleted items are kept 30 days in data\customers.json before being removed for good.
Tools button: briefing, weather, news, PC health, screenshots, copied-text tools, timers, Telugu mode.
Menu: theme Auto/Dark/Light, animation Full/Subtle/Off.

SETTINGS (right-click tray icon > Settings = config.json)
---------------------------------------------------------
business_name / business_phone / business_website / business_address / brand_color : quotation header
quote_terms : the terms printed on quotations
gst_percent : default 18
morning_briefing_time : "08:30"  ("" = off)     city / latitude / longitude : weather place
assistant_name : "Lalitha"      voice : "Zira" (female)     wake_threshold : 0.5 (lower = easier to wake)
After changing settings: right-click tray icon > Quit, then open Lalitha from the Desktop.

ON THIS PC (i3, 8 GB) EXPECT
----------------------------
Commands, maths, customers, timers: instant.   AI answers: 10-30 s.   Screen/text reading: 30-90 s.
Small offline AI can make mistakes - check prices and totals before sending to customers.

PROBLEMS?  Right-click tray icon > Open log, and send a screenshot to Claude.
