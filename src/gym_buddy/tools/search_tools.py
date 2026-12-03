"""Web search, for agents that need it. Not used by the report flow.

Importing this module builds a Serper client, which needs SERPER_API_KEY.
"""

from langchain_community.tools import GoogleSerperRun
from langchain_community.utilities import GoogleSerperAPIWrapper

search = GoogleSerperRun(api_wrapper=GoogleSerperAPIWrapper())
research_tool_list = [search]
