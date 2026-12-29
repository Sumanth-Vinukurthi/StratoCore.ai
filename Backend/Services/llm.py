import os
import traceback
from paddleocr import PaddleOCR
from langchain_chroma import Chroma
from langchain_experimental.graph_transformers import LLMGraphTransformer
from langchain_neo4j import Neo4jGraph
from langchain_community.document_compressors import JinaRerank
from sentence_transformers import SentenceTransformer
from pathlib import Path
from langchain_core.embeddings import Embeddings
from dotenv import load_dotenv
import truststore
from langchain_google_genai import ChatGoogleGenerativeAI,GoogleGenerativeAIEmbeddings
truststore.inject_into_ssl()
PROJECT_ROOT = Path(__file__).resolve().parent.parent
from google.cloud import speech_v2

try:
    
    load_dotenv()

    low_tier = ChatGoogleGenerativeAI(
        model = "gemini-3.5-flash-lite",
        temperature=0,
        vertexai=True,               
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION")
    )

    mid_tier = ChatGoogleGenerativeAI(
        model = "gemini-3.8-flash",
        temperature=0,
        vertexai=True,               
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION")
    )

    top_tier = ChatGoogleGenerativeAI(
        model = "gemini-3.1-pro-preview",
        temperature=0,
        vertexai=True,               
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION")
    )

    speech_client = speech_v2.SpeechClient()

    embedding_model_for_cache = GoogleGenerativeAIEmbeddings(
        model="text-embedding-004",  
        vertexai=True,               
        project=os.getenv("GCP_PROJECT_ID"),
        location=os.getenv("GCP_LOCATION"),
        task_type="SEMANTIC_SIMILARITY"
    )

    embedding_model = GoogleGenerativeAIEmbeddings(
            model="text-embedding-004",  
            vertexai=True,               
            project=os.getenv("GCP_PROJECT_ID"),
            location=os.getenv("GCP_LOCATION")
        )

    class MiniLMEmbeddings(Embeddings):

        def __init__(self, model):
            self.model = model

        def embed_documents(self, texts):
            return self.model.encode(texts).tolist()

        def embed_query(self, text):
            return self.model.encode([text])[0].tolist()


    MiniLM_model = SentenceTransformer("all-MiniLM-L6-v2")

    embedding_function = MiniLMEmbeddings(MiniLM_model)

    cache_store = Chroma(
                collection_name="semantic_cache",
                embedding_function=embedding_model_for_cache,
                persist_directory="Semantic_Caching/chroma_cache"
            )

    ocr = PaddleOCR(
    lang="en",
    use_doc_orientation_classify=False,
    use_doc_unwarping=False,
    use_textline_orientation=False,
    )

    vector_store = Chroma(
            collection_name="knowledge_base",
            embedding_function=embedding_model,
            persist_directory="chroma_db"
        )

    kgraph = Neo4jGraph(url=os.getenv("neo4j_url"), username=os.getenv("neo4j_username"), password=os.getenv("neo4j_password"), database=os.getenv("neo4j_db_name"))
    transformer = LLMGraphTransformer(llm=low_tier, ignore_tool_usage=True)
    print("Neo4j and transformer initialized")

    reranker = JinaRerank(
        jina_api_key=os.getenv("JINA_RERANKER_API_KEY"),
        model="jina-reranker-v2-base-multilingual",
        top_n=3)
    
    
except Exception as e:

    print("Error occurred while initializing LLM objects:", repr(e))
    traceback.print_exc()



