import json

def load_data():
    data = []
    try:
        with open("data.json", "r") as f:
            for line in f:
                data.append(json.loads(line))
    except:
        pass
    return data

def add_views():
    data = load_data()
    
    for d in data:
        if d["views"] is None:
            v = input(f"Views for '{d['title']}': ")
            d["views"] = int(v)

    with open("data.json", "w") as f:
        for d in data:
            f.write(json.dumps(d) + "\n")

def top_performers():
    data = load_data()
    data = [d for d in data if d["views"] is not None]
    
    top = sorted(data, key=lambda x: x["views"], reverse=True)[:5]

    print("\n🔥 TOP PERFORMERS:\n")
    for d in top:
        print(f"{d['title']} → {d['views']} views")

if __name__ == "__main__":
    print("1. Add Views")
    print("2. Show Top Videos")
    
    choice = input("Choose: ")

    if choice == "1":
        add_views()
    elif choice == "2":
        top_performers()
