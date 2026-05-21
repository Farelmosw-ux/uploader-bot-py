import os
import zipfile
import tempfile
import shutil
from pathlib import Path
from dotenv import load_dotenv
import aiosqlite
from github import Github, GithubException
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ConversationHandler, filters, ContextTypes
)
import git
from git import Repo
import asyncio

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
GITHUB_TOKEN_GLOBAL = os.getenv("GITHUB_TOKEN")

(REPO_NAME, REPO_DESC, REPO_PRIVATE, DELETE_REPO_CONFIRM, IMPORT_SOURCE, IMPORT_NEW_NAME,
 ZIP_FILE, SELECT_REPO, DOMAIN_NAME, DOMAIN_TYPE, DOMAIN_VALUE, SUBDOMAIN_NAME,
 ADD_DOMAIN_ID, ADD_SUBDOMAIN_NAME, ADD_SUBDOMAIN_TYPE, ADD_SUBDOMAIN_VALUE,
 DELETE_DOMAIN_ID) = range(17)

async def init_db():
    async with aiosqlite.connect("bot_data.db") as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                github_token TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS domains (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                domain_name TEXT,
                record_type TEXT,
                record_value TEXT,
                subdomain TEXT
            )
        """)
        await db.commit()

async def get_github_token(user_id):
    async with aiosqlite.connect("bot_data.db") as db:
        cursor = await db.execute("SELECT github_token FROM users WHERE user_id = ?", (user_id,))
        row = await cursor.fetchone()
        return row[0] if row else GITHUB_TOKEN_GLOBAL

async def set_github_token(user_id, token):
    async with aiosqlite.connect("bot_data.db") as db:
        await db.execute(
            "INSERT OR REPLACE INTO users (user_id, github_token) VALUES (?, ?)",
            (user_id, token)
        )
        await db.commit()

async def get_user_github(user_id):
    token = await get_github_token(user_id)
    if not token:
        return None, "❌ Belum set token. Gunakan /setgithub"
    try:
        g = Github(token)
        g.get_user().login
        return g, None
    except Exception as e:
        return None, f"❌ Token invalid: {str(e)}"

def create_loading_message(text):
    return f"⏳ {text}  \n✨ *Premium Feature* ✨"

async def send_reply(update: Update, text, **kwargs):
    if update.message is not None:
        return await update.message.reply_text(text, **kwargs)
    if update.callback_query is not None and update.callback_query.message is not None:
        return await update.callback_query.message.reply_text(text, **kwargs)
    return None

async def edit_loading(update, context, text, success=True):
    try:
        await context.bot.edit_message_text(
            chat_id=update.effective_chat.id,
            message_id=context.user_data.get("last_msg_id"),
            text=text,
            parse_mode="Markdown"
        )
    except:
        pass

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await send_reply(update, 
        "🌟 *Bot Premium GitHub & Domain Manager* 🌟\n\n"
        "✨ Upload ZIP ke GitHub (auto unarchive), kelola repo, domain virtual.\n"
        "Pilih fitur di bawah:",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📤 Upload ZIP ke GitHub", callback_data="upgit")],
            [InlineKeyboardButton("📁 Buat Repo", callback_data="crepos"),
             InlineKeyboardButton("🗑 Hapus Repo", callback_data="drepos")],
            [InlineKeyboardButton("📋 List Repo", callback_data="listrepos"),
             InlineKeyboardButton("🔄 Import Repo", callback_data="irepos")],
            [InlineKeyboardButton("🌐 Buat Domain/Subdomain", callback_data="csubdo"),
             InlineKeyboardButton("➕ Tambah Subdomain", callback_data="addsubdo")],
            [InlineKeyboardButton("❌ Hapus Subdomain", callback_data="delsubdo"),
             InlineKeyboardButton("📜 List Subdomain", callback_data="listsubdo")],
            [InlineKeyboardButton("🔧 Set GitHub Token", callback_data="setgithub")]
        ]),
        parse_mode="Markdown"
    )
    context.user_data["last_msg_id"] = msg.message_id

async def setgithub_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_reply(update, 
        "🔐 *Set GitHub Token*\nKirimkan Personal Access Token (repo, delete_repo scope)",
        parse_mode="Markdown"
    )
    return 1

async def setgithub_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    token = update.message.text.strip()
    user_id = update.effective_user.id
    try:
        g = Github(token)
        g.get_user().login
        await set_github_token(user_id, token)
        await send_reply(update, "✅ Token GitHub berhasil disimpan!")
    except:
        await send_reply(update, "❌ Token tidak valid. Coba /setgithub lagi")
    return ConversationHandler.END

async def crepos_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_reply(update, "📝 Masukkan *nama repository*:", parse_mode="Markdown")
    return REPO_NAME

async def crepos_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["repo_name"] = update.message.text.strip()
    await send_reply(update, "✏️ Deskripsi (atau '-' untuk kosong):", parse_mode="Markdown")
    return REPO_DESC

async def crepos_desc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    desc = update.message.text.strip()
    if desc == "-":
        desc = ""
    context.user_data["repo_desc"] = desc
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔒 Private", callback_data="private"),
         InlineKeyboardButton("🌍 Public", callback_data="public")]
    ])
    await send_reply(update, "Pilih visibilitas:", reply_markup=keyboard, parse_mode="Markdown")
    return REPO_PRIVATE

async def crepos_privacy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    private = query.data == "private"
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await query.edit_message_text(error)
        return ConversationHandler.END
    name = context.user_data["repo_name"]
    desc = context.user_data["repo_desc"]
    try:
        await asyncio.to_thread(g.get_user().create_repo, name, private=private, description=desc)
        await query.edit_message_text(f"✅ Repository `{name}` dibuat!", parse_mode="Markdown")
    except Exception as e:
        await query.edit_message_text(f"❌ Gagal: {str(e)}")
    return ConversationHandler.END

async def listrepos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await send_reply(update, create_loading_message("Mengambil daftar repo..."), parse_mode="Markdown")
    context.user_data["last_msg_id"] = msg.message_id
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await edit_loading(update, context, error, False)
        return
    repos = await asyncio.to_thread(lambda: list(g.get_user().get_repos()))
    if not repos:
        await edit_loading(update, context, "📭 Belum ada repository.", False)
        return
    text = "*📁 Daftar Repository:*\n\n"
    for repo in repos:
        text += f"• `{repo.name}` – {repo.description or '-'}\n"
    await edit_loading(update, context, text, True)

async def drepos_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await send_reply(update, error)
        return
    repos = await asyncio.to_thread(lambda: list(g.get_user().get_repos()))
    if not repos:
        await send_reply(update, "Tidak ada repo untuk dihapus.")
        return
    keyboard = [[InlineKeyboardButton(repo.name, callback_data=f"del_{repo.name}")] for repo in repos]
    await send_reply(update, "🗑 Pilih repo yang akan dihapus:", reply_markup=InlineKeyboardMarkup(keyboard))
    return DELETE_REPO_CONFIRM

async def drepos_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    repo_name = query.data.split("_", 1)[1]
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await query.edit_message_text(error)
        return ConversationHandler.END
    try:
        repo = await asyncio.to_thread(g.get_user().get_repo, repo_name)
        await asyncio.to_thread(repo.delete)
        await query.edit_message_text(f"✅ `{repo_name}` dihapus.", parse_mode="Markdown")
    except Exception as e:
        await query.edit_message_text(f"❌ Gagal: {str(e)}")
    return ConversationHandler.END

async def irepos_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_reply(update, "🔗 Masukkan URL repository yang ingin di-import:", parse_mode="Markdown")
    return IMPORT_SOURCE

async def irepos_source(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["import_source"] = update.message.text.strip()
    await send_reply(update, "📦 Nama repository baru untuk hasil import:", parse_mode="Markdown")
    return IMPORT_NEW_NAME

async def irepos_import(update: Update, context: ContextTypes.DEFAULT_TYPE):
    new_name = update.message.text.strip()
    source_url = context.user_data["import_source"]
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await send_reply(update, error)
        return ConversationHandler.END
    msg = await send_reply(update, create_loading_message("Mengimport repository..."), parse_mode="Markdown")
    context.user_data["last_msg_id"] = msg.message_id
    try:
        new_repo = await asyncio.to_thread(g.get_user().create_repo, new_name, private=False)
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = await asyncio.to_thread(Repo.clone_from, source_url, tmpdir)
            origin = new_repo.clone_url
            await asyncio.to_thread(repo.create_remote, "neworigin", origin)
            await asyncio.to_thread(repo.git.push, "--force", "neworigin", "HEAD:main")
        await edit_loading(update, context, f"✅ Import `{source_url}` ke `{new_name}` berhasil!", True)
    except Exception as e:
        await edit_loading(update, context, f"❌ Gagal: {str(e)}", False)
    return ConversationHandler.END

async def upgit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_reply(update, "📤 Kirim file ZIP project. Bot akan ekstrak dan push ke GitHub.")
    return ZIP_FILE

async def upgit_receive_zip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    if not doc.file_name.endswith('.zip'):
        await send_reply(update, "❌ Harus file .zip")
        return ZIP_FILE
    context.user_data["zip_file"] = doc.file_id
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await send_reply(update, error)
        return ConversationHandler.END
    repos = await asyncio.to_thread(lambda: list(g.get_user().get_repos()))
    if not repos:
        await send_reply(update, "Tidak ada repo. Buat dulu dengan /crepos")
        return ConversationHandler.END
    keyboard = [[InlineKeyboardButton(repo.name, callback_data=f"repo_{repo.name}")] for repo in repos]
    await send_reply(update, "Pilih repository tujuan:", reply_markup=InlineKeyboardMarkup(keyboard))
    return SELECT_REPO

async def upgit_select_repo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    repo_name = query.data.split("_", 1)[1]
    user_id = update.effective_user.id
    g, error = await get_user_github(user_id)
    if error:
        await query.edit_message_text(error)
        return ConversationHandler.END
    repo = await asyncio.to_thread(g.get_user().get_repo, repo_name)
    file_id = context.user_data["zip_file"]
    msg = await query.edit_message_text(create_loading_message("Mengupload ke GitHub..."), parse_mode="Markdown")
    context.user_data["last_msg_id"] = msg.message_id
    file = await context.bot.get_file(file_id)
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp_zip:
        await file.download_to_drive(tmp_zip.name)
        zip_path = tmp_zip.name
    extract_dir = tempfile.mkdtemp()
    with zipfile.ZipFile(zip_path, 'r') as zip_ref:
        zip_ref.extractall(extract_dir)
    try:
        for root, _, files in os.walk(extract_dir):
            for fname in files:
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, extract_dir)
                with open(full, 'rb') as f:
                    content = f.read()
                try:
                    await asyncio.to_thread(repo.create_file, rel, f"Upload {rel}", content, branch="main")
                except GithubException as e:
                    if e.status == 422:
                        contents = await asyncio.to_thread(repo.get_contents, rel)
                        await asyncio.to_thread(repo.update_file, rel, f"Update {rel}", content, contents.sha)
        await edit_loading(update, context, f"✅ ZIP berhasil diupload ke `{repo_name}` dan diekstrak!", True)
    except Exception as e:
        await edit_loading(update, context, f"❌ Gagal: {str(e)}", False)
    finally:
        os.unlink(zip_path)
        shutil.rmtree(extract_dir)
    return ConversationHandler.END

async def csubdo_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_reply(update, "🌐 Masukkan nama domain (contoh: example.com):")
    return DOMAIN_NAME

async def csubdo_domain(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["domain_name"] = update.message.text.strip()
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("A", callback_data="A"), InlineKeyboardButton("CNAME", callback_data="CNAME")],
        [InlineKeyboardButton("TXT", callback_data="TXT"), InlineKeyboardButton("MX", callback_data="MX")]
    ])
    await send_reply(update, "Pilih tipe record:", reply_markup=keyboard)
    return DOMAIN_TYPE

async def csubdo_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["record_type"] = query.data
    await query.edit_message_text("✏️ Masukkan nilai record (IP, domain, dll):")
    return DOMAIN_VALUE

async def csubdo_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["record_value"] = update.message.text.strip()
    await send_reply(update, "🔹 Subdomain (opsional, '-' jika tidak ada):")
    return SUBDOMAIN_NAME

async def csubdo_subdomain(update: Update, context: ContextTypes.DEFAULT_TYPE):
    sub = update.message.text.strip()
    if sub == "-":
        sub = ""
    user_id = update.effective_user.id
    async with aiosqlite.connect("bot_data.db") as db:
        await db.execute(
            "INSERT INTO domains (user_id, domain_name, record_type, record_value, subdomain) VALUES (?, ?, ?, ?, ?)",
            (user_id, context.user_data["domain_name"], context.user_data["record_type"],
             context.user_data["record_value"], sub)
        )
        await db.commit()
    await send_reply(update, "✅ Domain/subdomain berhasil dibuat!")
    return ConversationHandler.END

async def addsubdo_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    async with aiosqlite.connect("bot_data.db") as db:
        cursor = await db.execute("SELECT id, domain_name FROM domains WHERE user_id = ?", (user_id,))
        rows = await cursor.fetchall()
    if not rows:
        await send_reply(update, "Belum ada domain. Buat dulu dengan /csubdo")
        return
    keyboard = [[InlineKeyboardButton(f"{row[1]} (ID:{row[0]})", callback_data=f"add_{row[0]}")] for row in rows]
    await send_reply(update, "Pilih domain untuk menambah subdomain:", reply_markup=InlineKeyboardMarkup(keyboard))
    return ADD_DOMAIN_ID

async def addsubdo_select_domain(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    domain_id = int(query.data.split("_", 1)[1])
    context.user_data["parent_domain_id"] = domain_id
    await query.edit_message_text("✏️ Masukkan nama subdomain (contoh: www):")
    return ADD_SUBDOMAIN_NAME

async def addsubdo_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["sub_name"] = update.message.text.strip()
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("A", callback_data="A"), InlineKeyboardButton("CNAME", callback_data="CNAME")],
        [InlineKeyboardButton("TXT", callback_data="TXT"), InlineKeyboardButton("MX", callback_data="MX")]
    ])
    await send_reply(update, "Pilih tipe record:", reply_markup=keyboard)
    return ADD_SUBDOMAIN_TYPE

async def addsubdo_type(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["sub_type"] = query.data
    await query.edit_message_text("✏️ Masukkan nilai record:")
    return ADD_SUBDOMAIN_VALUE

async def addsubdo_value(update: Update, context: ContextTypes.DEFAULT_TYPE):
    value = update.message.text.strip()
    user_id = update.effective_user.id
    domain_id = context.user_data["parent_domain_id"]
    async with aiosqlite.connect("bot_data.db") as db:
        cursor = await db.execute("SELECT domain_name FROM domains WHERE id = ? AND user_id = ?", (domain_id, user_id))
        row = await cursor.fetchone()
        if not row:
            await send_reply(update, "Domain tidak ditemukan.")
            return ConversationHandler.END
        domain_name = row[0]
        await db.execute(
            "INSERT INTO domains (user_id, domain_name, record_type, record_value, subdomain) VALUES (?, ?, ?, ?, ?)",
            (user_id, domain_name, context.user_data["sub_type"], value, context.user_data["sub_name"])
        )
        await db.commit()
    await send_reply(update, f"✅ Subdomain `{context.user_data['sub_name']}.{domain_name}` ditambahkan!")
    return ConversationHandler.END

async def delsubdo_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    async with aiosqlite.connect("bot_data.db") as db:
        cursor = await db.execute("SELECT id, domain_name, subdomain FROM domains WHERE user_id = ?", (user_id,))
        rows = await cursor.fetchall()
    if not rows:
        await send_reply(update, "Tidak ada domain/subdomain untuk dihapus.")
        return
    keyboard = []
    for rid, dom, sub in rows:
        label = f"{sub}.{dom}" if sub else dom
        keyboard.append([InlineKeyboardButton(f"❌ {label}", callback_data=f"deldom_{rid}")])
    await send_reply(update, "Pilih yang akan dihapus:", reply_markup=InlineKeyboardMarkup(keyboard))
    return DELETE_DOMAIN_ID

async def delsubdo_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    rec_id = int(query.data.split("_", 1)[1])
    user_id = update.effective_user.id
    async with aiosqlite.connect("bot_data.db") as db:
        await db.execute("DELETE FROM domains WHERE id = ? AND user_id = ?", (rec_id, user_id))
        await db.commit()
    await query.edit_message_text("✅ Record dihapus.")
    return ConversationHandler.END

async def listsubdo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = await send_reply(update, create_loading_message("Mengambil daftar domain..."), parse_mode="Markdown")
    context.user_data["last_msg_id"] = msg.message_id
    user_id = update.effective_user.id
    async with aiosqlite.connect("bot_data.db") as db:
        cursor = await db.execute("SELECT domain_name, record_type, record_value, subdomain FROM domains WHERE user_id = ?", (user_id,))
        rows = await cursor.fetchall()
    if not rows:
        await edit_loading(update, context, "📭 Belum ada domain.", False)
        return
    text = "*📋 Daftar Domain & Subdomain:*\n\n"
    for dom, rtype, rval, sub in rows:
        full = f"{sub}.{dom}" if sub else dom
        text += f"• `{full}` → *{rtype}*: `{rval}`\n"
    await edit_loading(update, context, text, True)

async def menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    cmd = query.data
    if cmd == "upgit":
        await upgit_start(update, context)
    elif cmd == "crepos":
        await crepos_start(update, context)
    elif cmd == "drepos":
        await drepos_start(update, context)
    elif cmd == "listrepos":
        await listrepos(update, context)
    elif cmd == "irepos":
        await irepos_start(update, context)
    elif cmd == "csubdo":
        await csubdo_start(update, context)
    elif cmd == "addsubdo":
        await addsubdo_start(update, context)
    elif cmd == "delsubdo":
        await delsubdo_start(update, context)
    elif cmd == "listsubdo":
        await listsubdo(update, context)
    elif cmd == "setgithub":
        await setgithub_start(update, context)

def main():
    app = Application.builder().token(BOT_TOKEN).build()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(init_db())

    conv_setgithub = ConversationHandler(
        entry_points=[CommandHandler("setgithub", setgithub_start), CallbackQueryHandler(setgithub_start, pattern="^setgithub$")],
        states={1: [MessageHandler(filters.TEXT & ~filters.COMMAND, setgithub_token)]},
        fallbacks=[]
    )
    conv_crepos = ConversationHandler(
        entry_points=[CommandHandler("crepos", crepos_start), CallbackQueryHandler(crepos_start, pattern="^crepos$")],
        states={
            REPO_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, crepos_name)],
            REPO_DESC: [MessageHandler(filters.TEXT & ~filters.COMMAND, crepos_desc)],
            REPO_PRIVATE: [CallbackQueryHandler(crepos_privacy, pattern="^(private|public)$")]
        },
        fallbacks=[]
    )
    conv_drepos = ConversationHandler(
        entry_points=[CommandHandler("drepos", drepos_start), CallbackQueryHandler(drepos_start, pattern="^drepos$")],
        states={DELETE_REPO_CONFIRM: [CallbackQueryHandler(drepos_confirm, pattern="^del_")]},
        fallbacks=[]
    )
    conv_irepos = ConversationHandler(
        entry_points=[CommandHandler("irepos", irepos_start), CallbackQueryHandler(irepos_start, pattern="^irepos$")],
        states={
            IMPORT_SOURCE: [MessageHandler(filters.TEXT & ~filters.COMMAND, irepos_source)],
            IMPORT_NEW_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, irepos_import)]
        },
        fallbacks=[]
    )
    conv_upgit = ConversationHandler(
        entry_points=[CommandHandler("upgit", upgit_start), CallbackQueryHandler(upgit_start, pattern="^upgit$")],
        states={
            ZIP_FILE: [MessageHandler(filters.Document.ALL, upgit_receive_zip)],
            SELECT_REPO: [CallbackQueryHandler(upgit_select_repo, pattern="^repo_")]
        },
        fallbacks=[]
    )
    conv_csubdo = ConversationHandler(
        entry_points=[CommandHandler("csubdo", csubdo_start), CallbackQueryHandler(csubdo_start, pattern="^csubdo$")],
        states={
            DOMAIN_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, csubdo_domain)],
            DOMAIN_TYPE: [CallbackQueryHandler(csubdo_type, pattern="^(A|CNAME|TXT|MX)$")],
            DOMAIN_VALUE: [MessageHandler(filters.TEXT & ~filters.COMMAND, csubdo_value)],
            SUBDOMAIN_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, csubdo_subdomain)]
        },
        fallbacks=[]
    )
    conv_addsubdo = ConversationHandler(
        entry_points=[CommandHandler("addsubdo", addsubdo_start), CallbackQueryHandler(addsubdo_start, pattern="^addsubdo$")],
        states={
            ADD_DOMAIN_ID: [CallbackQueryHandler(addsubdo_select_domain, pattern="^add_")],
            ADD_SUBDOMAIN_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, addsubdo_name)],
            ADD_SUBDOMAIN_TYPE: [CallbackQueryHandler(addsubdo_type, pattern="^(A|CNAME|TXT|MX)$")],
            ADD_SUBDOMAIN_VALUE: [MessageHandler(filters.TEXT & ~filters.COMMAND, addsubdo_value)]
        },
        fallbacks=[]
    )
    conv_delsubdo = ConversationHandler(
        entry_points=[CommandHandler("delsubdo", delsubdo_start), CallbackQueryHandler(delsubdo_start, pattern="^delsubdo$")],
        states={DELETE_DOMAIN_ID: [CallbackQueryHandler(delsubdo_confirm, pattern="^deldom_")]},
        fallbacks=[]
    )
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(menu_callback, pattern="^(upgit|crepos|drepos|listrepos|irepos|csubdo|addsubdo|delsubdo|listsubdo|setgithub)$"))
    app.add_handler(conv_setgithub)
    app.add_handler(conv_crepos)
    app.add_handler(conv_drepos)
    app.add_handler(CommandHandler("listrepos", listrepos))
    app.add_handler(conv_irepos)
    app.add_handler(conv_upgit)
    app.add_handler(conv_csubdo)
    app.add_handler(conv_addsubdo)
    app.add_handler(conv_delsubdo)
    app.add_handler(CommandHandler("listsubdo", listsubdo))
    print("Bot started...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()