"""Mock OneDrive: folders, files and their permissions."""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP

from company_agent.servers.common import (
    MAX_RESULTS,
    READ,
    WRITE,
    Refusal,
    ServerContext,
    current_person,
    may_read,
    new_server,
)

EXCERPT = 160


def create(context: ServerContext) -> FastMCP:
    server = new_server("onedrive", "OneDrive", context)
    store = context.store

    def readable_files() -> list[dict[str, Any]]:
        person = current_person()
        return [
            file for file in store.read("onedrive")["files"] if may_read(person, file["readers"])
        ]

    def describe(file: dict[str, Any]) -> dict[str, Any]:
        return {key: file[key] for key in ("id", "path", "modified")}

    @server.tool(annotations=READ)
    def onedrive_list_folder(path: str = "/") -> dict[str, Any]:
        """Files and folders inside a folder, for example `/` or `/Projects/Helios`."""
        prefix = "/" + "".join(f"{part}/" for part in path.split("/") if part)
        inside = [file for file in readable_files() if file["path"].startswith(prefix)]
        if not inside and prefix != "/":
            raise Refusal(f"There is no folder '{path}', or you have no access to it.")
        rest = [file["path"].removeprefix(prefix) for file in inside]
        return {
            "folder": prefix,
            "folders": sorted({name.split("/")[0] for name in rest if "/" in name}),
            "files": [describe(f) for f, name in zip(inside, rest, strict=True) if "/" not in name],
        }

    @server.tool(annotations=READ)
    def onedrive_search(query: str) -> dict[str, Any]:
        """Search the names and the text of files. Returns files that contain any of the words,
        best match first, with an excerpt. Use a few distinctive words."""
        words = [word.casefold() for word in query.split() if len(word) > 1]
        if not words:
            raise Refusal("query must contain at least one word.")
        scored = []
        for file in readable_files():
            text = f"{file['path']}\n{file['text']}"
            lowered = text.casefold()
            hits = [word for word in words if word in lowered]
            if hits:
                position = max(0, lowered.find(hits[0]) - EXCERPT // 2)
                excerpt = " ".join(text[position : position + EXCERPT].split())
                scored.append((len(hits), {**describe(file), "excerpt": excerpt}))
        scored.sort(key=lambda item: -item[0])
        return {"total": len(scored), "files": [file for _, file in scored[:MAX_RESULTS]]}

    @server.tool(annotations=READ)
    def onedrive_read_file(file_id: str) -> dict[str, Any]:
        """The full text of a file. `file_id` comes from a search or a folder listing."""
        for file in readable_files():
            if file["id"] == file_id.strip():
                return {**describe(file), "text": file["text"]}
        raise Refusal(f"There is no file '{file_id}', or you have no access to it.")

    @server.tool(annotations=WRITE)
    def onedrive_save_document(document_id: str, folder: str) -> dict[str, Any]:
        """Save a generated document (D-...) in a OneDrive folder that all colleagues can read."""
        person = current_person()
        document = store.read("documents")["documents"].get(document_id)
        if document is None or document["owner"] != person.email:
            raise Refusal(f"There is no document '{document_id}'.")
        parts = [part for part in folder.split("/") if part.strip()]
        if not parts or ".." in parts:
            raise Refusal("folder must be a path like /Projects/Helios.")
        path = "/" + "/".join([*parts, document["filename"]])
        with store.change("onedrive") as state:
            if any(file["path"] == path for file in state["files"]):
                raise Refusal(f"A file already exists at {path}.")
            file = {
                "id": f"F-{len(state['files']) + 1}",
                "path": path,
                "modified": context.today().isoformat(),
                "readers": ["all"],
                "text": document["text"],
                "document": document_id,
            }
            state["files"].append(file)
        return describe(file)

    return server
