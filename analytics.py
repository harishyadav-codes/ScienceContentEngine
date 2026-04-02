import json
import os

DATA_FILE = "data.json"

# ---------- LOAD DATA ----------
def load_data():
    data = []
    
    if not os.path.exists(DATA_FILE):
        print("❌ data.json not found")
        return data

    with open(DATA_FILE, "r", encoding="utf-8") as f:
        for line in f:
            try:
                data.append(json.loads(line.strip()))
            except:
                continue

    return data

# ---------- SAVE DATA ----------
def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        for d in data:
            f.write(json.dumps(d) + "\n")

# ---------- ADD VIEWS ----------
def add_views():
    data = load_data()
    
    if not data:
        print("❌ No data found")
        return

    print("\n📥 Add views (press Enter to skip):\n")

    for d in data:
        if d.get("views") is None:
            try:
                v = input(f"{d.get('title')} → Views: ")
                
                if v.strip() == "":
                    continue

                d["views"] = int(v)
            except:
                print("⚠️ Invalid input, skipped")

    save_data(data)
    print("\n✅ Views updated successfully")

# ---------- TOP PERFORMERS ----------
def top_performers():
    data = load_data()
    data = [d for d in data if d.get("views") is not None]

    if not data:
        print("❌ No view data available")
        return

    data = sorted(data, key=lambda x: x["views"], reverse=True)

    print("\n🔥 TOP PERFORMERS:\n")
    for i, d in enumerate(data[:5], start=1):
        print(f"{i}. {d.get('title')} → {d.get('views')} views")

# ---------- BEST HOOKS ----------
def best_hooks():
    data = load_data()
    data = [d for d in data if d.get("views")]

    if not data:
        print("❌ No data with views")
        return

    data = sorted(data, key=lambda x: x["views"], reverse=True)[:5]

    print("\n🧠 BEST HOOK STYLES:\n")
    for d in data:
        print(f"- {d.get('title')}")

# ---------- SHOW ALL ----------
def show_all():
    data = load_data()

    if not data:
        print("❌ No data")
        return

    print("\n📊 ALL VIDEOS:\n")
    for i, d in enumerate(data, start=1):
        views = d.get("views")
        print(f"{i}. {d.get('title')} → {views if views else 'No data'}")

# ---------- DELETE BAD ENTRIES (OPTIONAL CLEANUP) ----------
def clean_data():
    data = load_data()

    cleaned = []
    for d in data:
        if d.get("title") and d.get("caption"):
            cleaned.append(d)

    save_data(cleaned)
    print("🧹 Cleaned invalid entries")

# ---------- MENU ----------
def menu():
    print("\n========== ANALYTICS ==========")
    print("1. Add Views")
    print("2. Show Top Videos")
    print("3. Show All Videos")
    print("4. Show Best Hooks")
    print("5. Clean Data")
    print("0. Exit")

    choice = input("\nEnter choice: ")

    if choice == "1":
        add_views()
    elif choice == "2":
        top_performers()
    elif choice == "3":
        show_all()
    elif choice == "4":
        best_hooks()
    elif choice == "5":
        clean_data()
    elif choice == "0":
        print("👋 Exiting...")
        exit()
    else:
        print("❌ Invalid choice")

# ---------- RUN ----------
if __name__ == "__main__":
    while True:
        menu()
