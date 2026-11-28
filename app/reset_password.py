"""Şifre sıfırlama (sunucuya erişimi olan kişi için; admin şifresi unutulursa).

Docker:   docker compose exec app python -m app.reset_password KULLANICI_ADI
Docker'sız: .venv\\Scripts\\python.exe -m app.reset_password KULLANICI_ADI
Kullanıcı adı verilmezse kullanıcılar listelenir. Rastgele geçici şifre üretilir ve ekrana yazılır;
giriş yapınca hemen değiştirilmelidir.
"""
import secrets
import sys

from app.db.database import init_db, transaction
from app.services import users


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    init_db()
    with transaction() as conn:
        rows = conn.execute("SELECT id, username, role FROM users ORDER BY id").fetchall()
    if not rows:
        print("Hiç kullanıcı yok: tarayıcıdan ilk kurulumu yapın.")
        return 1
    if len(sys.argv) < 2:
        print("Kullanıcılar:")
        for r in rows:
            print(f"  {r['username']}  ({r['role']})")
        print("Kullanım: python -m app.reset_password KULLANICI_ADI")
        return 1
    wanted = sys.argv[1].strip().lower()
    match = [r for r in rows if r["username"].lower() == wanted]
    if not match:
        print(f"'{sys.argv[1]}' adlı kullanıcı yok. Mevcutlar: " + ", ".join(r["username"] for r in rows))
        return 1
    password = secrets.token_urlsafe(9)
    users.change_password(match[0]["id"], match[0]["id"], password)
    print(f"Kullanıcı : {match[0]['username']}")
    print(f"Geçici şifre: {password}")
    print("Giriş yapınca şifrenizi hemen değiştirin.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
