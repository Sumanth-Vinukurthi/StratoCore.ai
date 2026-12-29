import uuid,os
from datetime import datetime, timezone
from Services.llm import cache_store
import truststore,time
# from langchain_chroma import Chroma
# from langchain_google_genai import GoogleGenerativeAIEmbeddings
truststore.inject_into_ssl()
# from dotenv import load_dotenv
# load_dotenv()
# embedding_model = GoogleGenerativeAIEmbeddings(
#         model="text-embedding-004",  
#         vertexai=True,               
#         project=os.getenv("GCP_PROJECT_ID"),
#         location=os.getenv("GCP_LOCATION"),
#         task_type="SEMANTIC_SIMILARITY"
#     )

# cache_store = Chroma(
#                 collection_name="semantic_cache",
#                 embedding_function=embedding_model,
#                 persist_directory="chroma_cache"
#             )

def add_to_cache(query: str, response: str):
    print("cached")
    cache_id = str(uuid.uuid4())
    cache_store.add_texts(
        texts=[query],
        metadatas=[{
            "response": response,
            "created_at": datetime.now(timezone.utc).timestamp(),
            "cache_id":cache_id
        }],
        ids=[cache_id]
    )

CACHE_TTL = 30 * 60  # 30 minutes

def get_cached_response(query: str):

    results = cache_store.similarity_search_with_score(
        query,
        k=5
    )

    if not results:
        return None

    current_time = time.time()

    for doc, score in results:

        created_at = doc.metadata["created_at"]
        age = current_time - created_at

        if age > CACHE_TTL:

            print("Deleting expired cache")

            cache_store.delete(
                ids=[doc.metadata["cache_id"]]
            )

            continue

        print("Cached response :",doc.page_content,score)

        if score <= 0.2:

            print("Found cached response")

            return {
                "response": doc.metadata["response"],
                "score": score,
                "created_at": created_at,
                "matched_query": doc.page_content
            }

    return None
