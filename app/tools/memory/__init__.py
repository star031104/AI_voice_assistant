
from __future__ import annotations

from typing import Any, Dict

from app.memory.manager import delete_memories, list_memories, retrieve_memories, update_memory, update_memories_by_query
from app.subagents.memory_agent import MemoryAgent
from app.tools.core.registry import Tool


def memory_retrieve_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get('query') or context.get('user_text') or '').strip()
    return MemoryAgent().run(query=query, context=context).to_dict()


def memory_list_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    reveal = bool(args.get('reveal_sensitive', False))
    memories = list_memories(context['config'], reveal_sensitive=reveal)
    return {'ok': True, 'tool': 'memory_list', 'memories': memories, 'summary': f'长期记忆数量：{len(memories)}'}


def memory_delete_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    query = str(args.get('query') or '').strip()
    memory_id = str(args.get('id') or '').strip()
    if not query and not memory_id:
        return {'ok': False, 'tool': 'memory_delete', 'error': '缺少 query 或 id', 'summary': '删除记忆需要指定关键词或记忆 ID。'}
    result = delete_memories(context['config'], query=query, memory_id=memory_id)
    return {'ok': True, 'tool': 'memory_delete', **result, 'summary': f"已删除 {result.get('deleted_count', 0)} 条记忆。"}


def memory_update_handler(args: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    memory_id = str(args.get('id') or args.get('memory_id') or '').strip()
    query = str(args.get('query') or args.get('target') or '').strip()
    content = str(args.get('content') or args.get('new_content') or '').strip()
    if not content:
        return {'ok': False, 'tool': 'memory_update', 'error': '缺少 content / new_content'}
    if memory_id:
        result = update_memory(context['config'], memory_id=memory_id, content=content)
    elif query:
        result = update_memories_by_query(context['config'], query=query, content=content)
    else:
        return {'ok': False, 'tool': 'memory_update', 'error': '缺少 id 或 query。memory_update 只用于修改已有记忆；保存新记忆请交给记忆抽取器。'}
    return {'tool': 'memory_update', **result, 'summary': f"已更新 {result.get('updated_count', 0)} 条记忆。" if result.get('ok') else result.get('error', '更新失败')}


MEMORY_RETRIEVE_TOOL = Tool(
    name='memory_retrieve',
    description='从长期记忆中召回与当前问题相关的信息。敏感信息默认脱敏，只有用户明确询问本人的联系方式/常住地时才可召回原文。',
    parameters={'type': 'object', 'properties': {'query': {'type': 'string', 'description': '用于召回长期记忆的查询文本'}}, 'required': ['query']},
    handler=memory_retrieve_handler,
)

MEMORY_LIST_TOOL = Tool(
    name='memory_list',
    description='列出长期记忆。一般用于用户要求查看你记住了什么。默认不显示敏感原文。',
    parameters={'type': 'object', 'properties': {'reveal_sensitive': {'type': 'boolean', 'description': '是否显示敏感原文，默认 false'}}, 'required': []},
    handler=memory_list_handler,
)

MEMORY_DELETE_TOOL = Tool(
    name='memory_delete',
    description='删除长期记忆。适合用户说“忘记我的微信”“删除我的QQ”“不要再记住某件事”。敏感记忆删除建议确认。',
    parameters={'type': 'object', 'properties': {'query': {'type': 'string', 'description': '要删除的记忆关键词'}, 'id': {'type': 'string', 'description': '可选，记忆ID'}}, 'required': []},
    handler=memory_delete_handler,
    risk_level='medium', write=True, requires_confirmation=True,
)

MEMORY_UPDATE_TOOL = Tool(
    name='memory_update',
    description='更新/修改某条已有长期记忆。仅当用户明确要求修改已有记忆时使用；普通“记住/保存新信息”不要调用此工具，而由记忆抽取器自动保存。需要提供记忆 ID 和新内容。',
    parameters={'type': 'object', 'properties': {'id': {'type': 'string', 'description': '可选，已有记忆ID'}, 'query': {'type': 'string', 'description': '可选，要更新的已有记忆关键词，如 微信、QQ、回复风格'}, 'content': {'type': 'string', 'description': '新的记忆内容'}}, 'required': ['content']},
    handler=memory_update_handler,
    risk_level='medium', write=True, requires_confirmation=True,
)

from app.tools.memory.memory_search import MEMORY_SEARCH_TOOL, memory_search_handler
from app.tools.memory.memory_get import MEMORY_GET_TOOL, memory_get_handler
