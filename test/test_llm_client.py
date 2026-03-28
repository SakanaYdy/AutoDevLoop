from ..client.langgraph_qwen_client import LLMClient

if __name__ == "__main__":
    llm_client = LLMClient()

    api_key = llm_client.read_api_key_from_env()
    print(f"API Key: {api_key}")
    
    
    response = llm_client._call_qwen("Hello, how are you?")
    print(response)
