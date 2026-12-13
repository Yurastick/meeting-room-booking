
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.session import engine
from app.models import User
from app.core.security import hash_password


users = [
    {
        "username": "alice",
        "password": "alice-secret",
        "role": "employee",
    },
    {
        "username": "bob",
        "password": "bob-secret",
        "role": "employee",
    },
    {
        "username": "admin",
        "password": "admin-secret",
        "role": "admin",
    },
]


async def main():
    SessionLocal = async_sessionmaker(
        engine,
        expire_on_commit=False,
    )

    async with SessionLocal() as session:
        for user_data in users:
            result = await session.execute(
                select(User).where(
                    User.username == user_data["username"]
                )
            )

            existing_user = result.scalar_one_or_none()

            if existing_user:
                print(f"Пользователь {user_data['username']} уже существует")
                continue

            new_user = User(
                username=user_data["username"],
                password_hash=hash_password(user_data["password"]),
                role=user_data["role"],
            )

            session.add(new_user)
            print(f"Создан пользователь: {user_data['username']}")

        await session.commit()

    await engine.dispose()
    print("Начальные пользователи добавлены!")


if __name__ == "__main__":
    asyncio.run(main())
