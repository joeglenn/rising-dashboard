# Copyright 2026 Joe Glenn
"""One GitHub user's stars, newest first."""
import os

LOGIN = os.environ.get("GITHUB_LOGIN", "")  # empty: the Stars page says it isn't set up
QUERY = """query($login:String!,$after:String){user(login:$login){starredRepositories(first:100,after:$after,
orderBy:{field:STARRED_AT,direction:DESC}){pageInfo{hasNextPage endCursor} edges{starredAt node{databaseId nameWithOwner
description stargazerCount createdAt pushedAt isArchived primaryLanguage{name}
repositoryTopics(first:8){nodes{topic{name}}} latestRelease{tagName publishedAt}}}}}}"""


def collect(client, login):
    rows, after = [], None
    while True:
        page = client.graphql(QUERY, {"login": login, "after": after})["user"]["starredRepositories"]
        for e in page["edges"]:
            n, rel = e["node"], e["node"]["latestRelease"] or {}
            rows.append({"n": n["nameWithOwner"], "id": n.get("databaseId"), "d": (n["description"] or "")[:300], "s": n["stargazerCount"],
                         "c": n["createdAt"][:10], "p": (n["pushedAt"] or n["createdAt"])[:10], "a": n["isArchived"],
                         "l": (n["primaryLanguage"] or {}).get("name", ""),
                         "t": [t["topic"]["name"] for t in n["repositoryTopics"]["nodes"]],
                         "at": e["starredAt"][:10], "r": [rel.get("tagName"), (rel.get("publishedAt") or "")[:10]]})
        if not page["pageInfo"]["hasNextPage"]:
            return rows
        after = page["pageInfo"]["endCursor"]
