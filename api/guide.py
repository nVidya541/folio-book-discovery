import os
import re
from typing import TypedDict


class GuideState(TypedDict):
    book: dict
    mode: str
    result: str


async def generate_guide(book: dict) -> dict[str, str]:
    """Route guide generation through LangGraph, with a transparent no-key fallback."""
    from langchain_core.prompts import ChatPromptTemplate
    from langchain_openai import ChatOpenAI
    from langgraph.graph import END, StateGraph

    async def prepare_context(state: GuideState) -> GuideState:
        book_data = state["book"]
        book_data["title"] = str(book_data.get("title") or "this book")[:200]
        book_data["authors"] = [str(author)[:100] for author in book_data.get("authors", [])[:5]]
        book_data["description"] = re.sub(r"<[^>]*>", "", str(book_data.get("description") or ""))[:2000]
        return {**state, "book": book_data}

    async def write_guide(state: GuideState) -> GuideState:
        book_data = state["book"]
        prompt = ChatPromptTemplate.from_messages([
            ("system", "Create a spoiler-free book-club guide using only the supplied catalog metadata. Do not summarize plot events, reveal twists or endings, or invent facts. If the description is sparse, say that the prompts are general."),
            ("human", "Title: {title}\nAuthors: {authors}\nCatalog description: {description}\nGive three concise discussion prompts in 100 words or fewer."),
        ])
        chain = prompt | ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), temperature=0.2)
        response = await chain.ainvoke(book_data)
        return {**state, "result": str(response.content), "mode": "ai"}

    async def fallback_guide(state: GuideState) -> GuideState:
        title = state["book"]["title"]
        result = (
            f"Quick reading prompts for {title}:\n"
            "1. What questions or expectations do you have before reading?\n"
            "2. Which choices or relationships seem most important as you read?\n"
            "3. What would you like to discuss after finishing?\n"
            "These are general prompts, not an AI-generated analysis."
        )
        return {**state, "result": result, "mode": "catalog-fallback"}

    def choose_generator(_: GuideState) -> str:
        return "model" if os.getenv("OPENAI_API_KEY") else "fallback"

    graph = StateGraph(GuideState)
    graph.add_node("prepare_context", prepare_context)
    graph.add_node("write_guide", write_guide)
    graph.add_node("fallback_guide", fallback_guide)
    graph.set_entry_point("prepare_context")
    graph.add_conditional_edges(
        "prepare_context",
        choose_generator,
        {"model": "write_guide", "fallback": "fallback_guide"},
    )
    graph.add_edge("write_guide", END)
    graph.add_edge("fallback_guide", END)
    result = await graph.compile().ainvoke({"book": book, "result": "", "mode": ""})
    return {"text": result["result"], "mode": result["mode"]}
