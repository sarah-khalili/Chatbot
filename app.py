"""
Main application entry point for the movie recommendation chatbot.

This script connects to a PostgreSQL database via SQLAlchemy, loads all
available movie records from the ``netflix_titles`` table, converts them
into ``Document`` objects, builds a vector store using a HuggingFace
embedding model, and then constructs a conversational Retrieval chain
to answer natural-language questions with memory.

It also wires a simple LangGraph node that invokes the chain. Chat history
is both (a) kept in RAM for the active run via ConversationBufferMemory,
and (b) persisted in PostgreSQL via save_message/load_messages for
multi-session continuity.

**Update:** The application can now run as a FastAPI web server with JWT 
authentication. It supports multiple user accounts (normal users and admins) 
with role-based access. Normal users can chat with the bot, and admin users 
can additionally view conversation history of all users.
"""

import os
from datetime import datetime
from typing import TypedDict, List, Any

from langchain.chains import ConversationalRetrievalChain
from langchain_community.docstore.document import Document
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_openai import ChatOpenAI
from langchain.memory import ConversationBufferMemory
from langgraph.graph import StateGraph

# FastAPI and authentication imports
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from auth import get_current_user, get_current_admin, create_access_token, verify_password, get_password_hash
# DB helpers (ORM models + chat history helpers)
from db import NetflixTitle, ChatHistory, User, get_session, save_message, load_messages

# ---------------------------
# 1) Read documents from DB
# ---------------------------
def load_documents() -> List[Document]:
    """
    Read all movie entries from the database and convert them into
    ``Document`` objects for embedding.
    """
    docs: List[Document] = []
    session = get_session()
    try:
        movies: List[NetflixTitle] = session.query(NetflixTitle).all()
        for m in movies:
            content = (
                f"Title: {m.Title}\n"
                f"Year: {m.Year}\n"
                f"Rating: {m.Rating}\n"
                f"Genres: {m.Genres or 'N/A'}\n"
                f"Cast: {m.Cast_list or 'N/A'}\n"
                f"Director: {m.DIRECTOR or 'N/A'}\n"
                f"Description: {m.Description or 'N/A'}"
            )
            docs.append(Document(page_content=content, metadata={"title": m.Title}))
    finally:
        session.close()
    return docs

# ---------------------------
# 2) Build vector store
# ---------------------------
def build_vector_store(docs: List[Document]) -> FAISS:
    """
    Construct a FAISS vector store from the provided documents using
    multilingual embeddings (better for Persian + English).
    """
    # بهتر برای فارسی/انگلیسی نسبت به MiniLM-L6-v2
    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    )
    vectorstore: FAISS = FAISS.from_documents(docs, embeddings)
    return vectorstore

# ---------------------------
# 3) Build conversational chain
# ---------------------------
def build_conv_chain(vectorstore: FAISS, memory: ConversationBufferMemory) -> ConversationalRetrievalChain:
    """
    Create a memory-aware conversational retrieval chain.
    Uses question/answer keys, so memory must map to these keys.
    """
    if "OPENAI_API_KEY" not in os.environ:
        raise EnvironmentError(
            "⚠️ Environment variable OPENAI_API_KEY not set. Please set your OpenAI API key before running."
        )
    llm = ChatOpenAI(model_name="gpt-3.5-turbo", temperature=0)
    retriever = vectorstore.as_retriever(search_kwargs={"k": 4})
    chain = ConversationalRetrievalChain.from_llm(
        llm=llm,
        retriever=retriever,
        memory=memory,
        return_source_documents=True,
    )
    return chain

# ---------------------------
# 4) LangGraph glue
# ---------------------------
class ConversationState(TypedDict):
    user_input: str
    response: str | None
    source_documents: List[Any] | None

def build_conversation_graph(conv_chain: ConversationalRetrievalChain):
    """
    LangGraph wrapper: one node that invokes the conversational chain.
    """
    builder = StateGraph(state_schema=ConversationState)

    def answer_question(state: ConversationState) -> ConversationState:
        query = state["user_input"]
        # ConversationalRetrievalChain expects {'question': ...}
        result = conv_chain.invoke({"question": query})
        # result keys: 'answer', 'source_documents'
        return {
            "user_input": query,
            "response": result.get("answer"),
            "source_documents": result.get("source_documents", []),
        }

    builder.add_node("answer_question", answer_question)
    builder.set_entry_point("answer_question")
    return builder.compile()

# ---------------------------
# 5) CLI app
# ---------------------------
def main() -> None:
    # Load docs and VDB
    print("⏳ در حال بارگذاری داده‌ها از پایگاه داده...")
    documents = load_documents()
    print(f"✅ {len(documents)} رکورد بارگذاری شد.")
    vectorstore = build_vector_store(documents)

    # Session (برای چندکاربره: بعداً از user_id/session_id واقعی استفاده می‌شود)
    SESSION_ID = os.getenv("CHAT_SESSION_ID", "default_session")

    # حافظه: باید با کلیدهای question/answer هماهنگ باشد
    memory = ConversationBufferMemory(
        memory_key="chat_history",
        input_key="question",
        output_key="answer",
        return_messages=True,
    )

    # Bootstrap RAM memory from DB (حافظه‌ی بلندمدت → کوتاه‌مدت)
    try:
        for role, msg in load_messages(SESSION_ID):
            if role == "user":
                memory.chat_memory.add_user_message(msg)
            else:
                memory.chat_memory.add_ai_message(msg)
    except Exception as e:
        print(f"⚠️ هشدار در بارگذاری حافظه از DB: {e}")

    # Conversational chain + LangGraph
    conv_chain = build_conv_chain(vectorstore, memory)
    conversation_graph = build_conversation_graph(conv_chain)

    print("\n🤖 چت‌بات آماده است! برای خروج 'exit' یا 'quit' را تایپ کنید.")
    while True:
        query = input("\n🎬 سوال خود را بپرسید: ").strip()
        if query.lower() in {"exit", "quit"}:
            print("👋 خداحافظ!")
            break

        state = {"user_input": query}
        result = conversation_graph.invoke(state)

        answer = result.get("response") or "پاسخی پیدا نشد."
        print("\n💬 پاسخ:")
        print(answer)

        # Persist this turn to DB (حافظه دائمی)
        try:
            save_message(SESSION_ID, "user", query)
            save_message(SESSION_ID, "assistant", answer)
        except Exception as e:
            print(f"⚠️ هشدار در ذخیرهٔ پیام در DB: {e}")

        # Optional: show retrieved titles
        sources = [doc.metadata.get("title", "") for doc in (result.get("source_documents") or [])]
        if sources:
            print("📚 منابع:", ", ".join([s for s in sources if s]))

# ---------------------------
# 6) FastAPI Web API (JWT Authentication & Multi-user)
# ---------------------------
# Initialize FastAPI application
app = FastAPI(title="MovieChatbotAPI", description="Chatbot API with JWT authentication for movie recommendations")

# Enable CORS for all origins (for front-end integration like Streamlit)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic models for request/response schemas
class UserCreate(BaseModel):
    username: str
    password: str

class LoginData(BaseModel):
    username: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str

class UserOut(BaseModel):
    username: str
    role: str

    class Config:
        from_attributes = True  # ✅ جدید

class Question(BaseModel):
    question: str

class Answer(BaseModel):
    answer: str
    sources: List[str] = []

class ChatMessage(BaseModel):
    role: str
    message: str
    created_at: datetime

    class Config:
        from_attributes = True  # ✅ جدید

        
# Global store for vector index and user sessions
vectorstore_global: FAISS | None = None
user_sessions: dict[str, dict[str, Any]] = {}

# Startup event: load documents and build vector store once
@app.on_event("startup")
def startup_event():
    global vectorstore_global
    print("⏳ در حال بارگذاری داده‌ها برای API...")
    docs = load_documents()
    vectorstore_global = build_vector_store(docs)
    print(f"✅ {len(docs)} رکورد در وکتوراستور بارگذاری شد.")

# User registration endpoint (open to all)
@app.post("/register", response_model=UserOut)
def register_user(user_data: UserCreate):
    username = user_data.username.strip().lower()
    # تبدیل صریح و کوتاه‌سازی مقدار password برای جلوگیری از نوع‌های عجیب
    password = user_data.password
    # Debug log (برای توسعه: ببینیم دقیقاً چه مقدار پاس میشه)
    print("DEBUG /register - raw password repr:", repr(password), " type:", type(password))
    session = get_session()
    try:
        existing_user = session.query(User).filter_by(username=username).first()
        if existing_user:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                                detail="این نام کاربری قبلاً ثبت شده است.")
        user_count = session.query(User).count()
        role = "admin" if user_count == 0 else "user"
        # تلاش برای هش کردن؛ اگر طول >72b باشد، ValueError می‌آید
        try:
            hashed_pw = get_password_hash(password)
        except ValueError as e:
            # برگردوندن خطای 400 با پیام واضح به کلاینت
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
        new_user = User(username=username, password_hash=hashed_pw, role=role)
        session.add(new_user)
        session.commit()
        session.refresh(new_user)
    finally:
        session.close()
    return new_user  # Pydantic UserOut will include username and role

# Login endpoint - returns JWT token if credentials are correct
@app.post("/login", response_model=Token)
def login_user(login_data: LoginData):
    username = login_data.username.strip().lower()
    password = login_data.password
    session = get_session()
    try:
        user = session.query(User).filter_by(username=username).first()
    finally:
        session.close()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="نام کاربری یا رمز عبور اشتباه است.")
    # Generate JWT token for the user
    access_token = create_access_token({"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

# Ask question endpoint (requires authentication)
@app.post("/ask", response_model=Answer)
def ask_question(question: Question, current_user: User = Depends(get_current_user)):
    query = question.question

    # اگر برای کاربر زنجیره یا گرافی ساخته نشده، بساز
    if current_user.username not in user_sessions:
        memory = ConversationBufferMemory(
            memory_key="chat_history",
            input_key="question",
            output_key="answer",
            return_messages=True,
        )

        # بازیابی تاریخچهٔ کاربر از DB
        try:
            for role, msg in load_messages(current_user.username):
                if role == "user":
                    memory.chat_memory.add_user_message(msg)
                else:
                    memory.chat_memory.add_ai_message(msg)
        except Exception as e:
            print(f"⚠️ هشدار در بازیابی تاریخچهٔ چت از DB: {e}")

        # ساخت chain
        try:
            conv_chain = build_conv_chain(vectorstore_global, memory)
        except EnvironmentError as e:
            raise HTTPException(status_code=500, detail=str(e))

        # ساخت LangGraph
        conversation_graph = build_conversation_graph(conv_chain)

        # ذخیره هر دو در user_sessions
        user_sessions[current_user.username] = {
            "chain": conv_chain,
            "graph": conversation_graph
        }

    else:
        session_data = user_sessions[current_user.username]
        if "graph" not in session_data:
            session_data["graph"] = build_conversation_graph(session_data["chain"])
        conversation_graph = session_data["graph"]

    # اجرای گراف
    state = {"user_input": query}
    result = conversation_graph.invoke(state)

    answer = result.get("response") or "پاسخی پیدا نشد."
    sources = result.get("source_documents") or []

    # ذخیره در پایگاه داده
    try:
        save_message(current_user.username, "user", query)
        save_message(current_user.username, "assistant", answer)
    except Exception as e:
        print(f"⚠️ هشدار در ذخیرهٔ پیام‌ها در DB: {e}")

    # استخراج منابع
    source_titles = [doc.metadata.get("title", "") for doc in sources if doc]
    source_titles = [title for title in source_titles if title]

    return {"answer": answer, "sources": source_titles}
# Get current user's chat history (requires auth)
@app.get("/me/history", response_model=List[ChatMessage])
def get_own_history(current_user: User = Depends(get_current_user)):
    session = get_session()
    try:
        records = session.query(ChatHistory)\
            .filter_by(session_id=current_user.username)\
            .order_by(ChatHistory.id.asc()).all()
    finally:
        session.close()
    history = [ChatMessage.from_orm(msg) for msg in records]
    return history

# Admin endpoint: list all users (requires admin role)
@app.get("/admin/users", response_model=List[UserOut])
def list_all_users(current_admin: User = Depends(get_current_admin)):
    session = get_session()
    try:
        users = session.query(User).all()
    finally:
        session.close()
    return [UserOut.from_orm(u) for u in users]

# Admin endpoint: get chat history of a specific user (requires admin)
@app.get("/admin/history/{username}", response_model=List[ChatMessage])
def get_user_history(username: str, current_admin: User = Depends(get_current_admin)):
    session = get_session()
    try:
        target_user = session.query(User).filter_by(username=username).first()
        if target_user is None:
            raise HTTPException(status_code=404, detail="کاربر یافت نشد.")
        records = session.query(ChatHistory)\
                    .filter_by(session_id=username)\
                    .order_by(ChatHistory.id.asc()).all()
    finally:
        session.close()
    return [ChatMessage.from_orm(msg) for msg in records]

if __name__ == "__main__":
    main()