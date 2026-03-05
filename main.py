"""
飞书聊天机器人 - Matrix Agent 连接服务
"""
import os
import json
import time
from typing import Optional
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import JSONResponse
import requests
import uvicorn

app = FastAPI(title="飞书Matrix机器人", version="1.0.0")

# 从环境变量获取飞书配置
APP_ID = os.environ.get("FEISHU_APP_ID", "")
APP_SECRET = os.environ.get("FEISHU_APP_SECRET", "")
MATRIX_AGENT_URL = os.environ.get("MATRIX_AGENT_URL", "http://localhost:8000")

# 缓存token
_tenant_access_token: Optional[str] = None
_token_expires_at: float = 0


def get_tenant_access_token() -> str:
    """获取tenant_access_token"""
    global _tenant_access_token, _token_expires_at
    
    if _tenant_access_token and time.time() < _token_expires_at:
        return _tenant_access_token
    
    url = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
    headers = {"Content-Type": "application/json; charset=utf-8"}
    payload = {"app_id": APP_ID, "app_secret": APP_SECRET}
    
    response = requests.post(url, headers=headers, json=payload)
    data = response.json()
    
    if data.get("code") == 0:
        _tenant_access_token = data["tenant_access_token"]
        _token_expires_at = time.time() + data.get("expire", 7200) - 300
        return _tenant_access_token
    else:
        raise Exception(f"获取token失败: {data}")


def send_message(message_id: str, content: str):
    """发送消息给用户"""
    token = get_tenant_access_token()
    
    url = f"https://open.feishu.cn/open-apis/im/v1/messages/{message_id}/reply"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }
    
    payload = {
        "msg_type": "text",
        "content": json.dumps({"text": content})
    }
    
    requests.post(url, headers=headers, json=payload)


async def call_matrix_agent(command: str) -> str:
    """调用Matrix Agent执行命令"""
    try:
        response = requests.post(
            f"{MATRIX_AGENT_URL}/api/execute",
            json={"command": command},
            timeout=120
        )
        
        if response.status_code == 200:
            result = response.json()
            return result.get("response", "命令执行完成")
        else:
            return f"命令执行失败: {response.status_code}"
            
    except requests.exceptions.Timeout:
        return "命令执行超时，请稍后重试"
    except Exception as e:
        return f"执行出错: {str(e)}"


async def process_message(message_id: str, user_id: str, text: str):
    """处理收到的消息"""
    text = text.strip()
    
    if not text:
        welcome_text = """你好！我是Matrix Agent助手

我可以帮你执行各种命令！
直接发送你的需求即可！"""
        send_message(message_id, welcome_text)
        return
    
    send_message(message_id, "收到命令，正在处理中...")
    result = await call_matrix_agent(text)
    send_message(message_id, f"执行结果：\n{result}")


@app.get("/")
async def root():
    return {"status": "ok", "service": "飞书Matrix机器人"}


@app.post("/webhook")
async def feishu_webhook(request: Request, background_tasks: BackgroundTasks):
    try:
        body = await request.json()
        
        # URL验证
        if body.get("type") == "url_verification":
            return JSONResponse(content={"challenge": body.get("challenge")})
        
        header = body.get("header", {})
        event_type = header.get("event_type")
        
        if event_type == "im.message.receive_v1":
            event = body.get("event", {})
            message = event.get("message", {})
            
            message_id = message.get("message_id")
            msg_type = message.get("message_type")
            user_id = message.get("sender_id", {}).get("user_id")
            
            if msg_type == "text":
                content = json.loads(message.get("content", "{}"))
                text = content.get("text", "")
                background_tasks.add_task(process_message, message_id, user_id, text)
        
        return JSONResponse(content={"msg": "received"})
        
    except Exception as e:
        print(f"处理飞书回调出错: {e}")
        return JSONResponse(content={"msg": "error"}, status_code=500)


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
