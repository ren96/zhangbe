"""账本管理系统 - 主入口文件"""
import sys
import logging
from config import logger
from utils import ErrorHandler
import storage  # noqa: F401  提前导入，确保打包后 SQLite 存储层可用
from login import LoginSystem


def main():
    """应用程序主函数"""
    logger.info("=== 账本管理系统启动 ===")
    logger.info("启动账本管理系统...")
    try:
        app = LoginSystem()
        logger.info("LoginSystem实例创建成功")
    except Exception as e:
        ErrorHandler.handle_error(e, "程序启动失败")
        sys.exit(1)
    finally:
        logger.info("=== 账本管理系统退出 ===")


if __name__ == "__main__":
    main()