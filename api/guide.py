import os
from typing import TypedDict


class GuideState(TypedDict):
    book: dict
    result: str


async def generate_guide(book: dict) -> str:
    """Run a small LangGraph flow, using an LLM only when explicitly configured."""
    if not os.getenv("OPENAI_API_KEY"):
        title = book.get("title", "this book")
        author = ", ".join(book.get("authors", [])) or "the author"
        return f"Reading guide for {title}: notice how {author} develops the central conflict, track one character’s changing perspective, and bring one passage that surprised you to your next book-club discussion. This lightweight preview is not an LLM-generated analysis."

    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI
    from langgraph.graph import END, StateGraph

    async def write_guide(state: GuideState) -> GuideState:
        book_data = state["book"]
        prompt = ChatPromptTemplate.from_messages([
            ("system", "Write a concise spoiler-free reading guide based only on the supplied catalog metadata. Note uncertainty; do not invent plot facts."),
            ("human", "Title: {title}\nAuthors: {authors}\nDescription: {description}\nGive 3 discussion prompts in 100 words or fewer."),
        ])
        chain = prompt | ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.2)
        response = await chain.ainvoke(book_data)
        return {"book": book_data, "result": str(response.content)}

    graph = StateGraph(GuideState)
    graph.add_node("write_guide", write_guide)
    graph.set_entry_point("write_guide")
    graph.add_edge("write_guide", END)
    result = await graph.compile().ainvoke({"book": book, "result": ""})
    return result["result"]
