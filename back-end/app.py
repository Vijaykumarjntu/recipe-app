import os
import json
import math
import sqlite3
from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

app = Flask(__name__)
CORS(app)

# SQLite database connection
def get_db_connection():
    conn = sqlite3.connect('recipes.db')
    conn.row_factory = sqlite3.Row
    return conn

# Create tables if they don't exist
def init_db():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cuisine TEXT,
            title TEXT,
            rating REAL,
            prep_time INTEGER,
            cook_time INTEGER,
            total_time INTEGER,
            description TEXT,
            nutrients TEXT,
            serves TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Create indexes
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recipes_rating ON recipes(rating)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recipes_cuisine ON recipes(cuisine)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recipes_title ON recipes(title)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_recipes_total_time ON recipes(total_time)")
    
    conn.commit()
    conn.close()
    print("SQLite database initialized successfully!")

# Parse and load JSON data into database
def load_recipes_from_json(file_path):
    try:
        with open(file_path, 'r') as file:
            data = json.load(file)
        
        # Handle the specific dictionary structure with numeric keys
        if isinstance(data, dict):
            # Extract all values from the dictionary (these are the recipes)
            recipes = list(data.values())
            print(f"Found {len(recipes)} recipes in dictionary structure")
        elif isinstance(data, list):
            # If JSON is already a list of recipes
            recipes = data
            print(f"Found {len(recipes)} recipes in list structure")
        else:
            print("Error: Unexpected JSON structure")
            return
            
    except FileNotFoundError:
        print(f"Error: File {file_path} not found.")
        return
    except json.JSONDecodeError:
        print("Error: Invalid JSON format.")
        return
    except Exception as e:
        print(f"Error reading JSON file: {e}")
        return
    
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        # Clear existing data
        cursor.execute("DELETE FROM recipes")
        
        success_count = 0
        for i, recipe in enumerate(recipes):
            # Skip if it's not a dictionary
            if not isinstance(recipe, dict):
                print(f"Skipping non-dictionary item at index {i}: {type(recipe)}")
                continue
                
            # Handle NaN values with better error checking
            rating = recipe.get('rating')
            if rating == 'nan' or rating is None or not isinstance(rating, (int, float)):
                rating = None
            
            prep_time = recipe.get('prep_time')
            if prep_time == 'nan' or prep_time is None or not isinstance(prep_time, (int, float)):
                prep_time = None
            
            cook_time = recipe.get('cook_time')
            if cook_time == 'nan' or cook_time is None or not isinstance(cook_time, (int, float)):
                cook_time = None
            
            total_time = recipe.get('total_time')
            if total_time == 'NaN' or total_time is None or not isinstance(total_time, (int, float)):
                total_time = None
            
            # Get nutrients with default empty dict
            nutrients = recipe.get('nutrients', {})
            if not isinstance(nutrients, dict):
                nutrients = {}
            
            # Insert into database
            try:
                cursor.execute("""
                    INSERT INTO recipes 
                    (cuisine, title, rating, prep_time, cook_time, total_time, 
                     description, nutrients, serves)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    recipe.get('cuisine'),
                    recipe.get('title'),
                    rating,
                    prep_time,
                    cook_time,
                    total_time,
                    recipe.get('description'),
                    json.dumps(nutrients),
                    recipe.get('serves')
                ))
                success_count += 1
                
                # Print progress for large datasets
                if success_count % 100 == 0:
                    print(f"Processed {success_count} recipes...")
                    
            except Exception as e:
                print(f"Error inserting recipe at index {i}: {e}")
                print(f"Problematic recipe data: {recipe}")
        
        conn.commit()
        conn.close()
        print(f"Successfully loaded {success_count} out of {len(recipes)} recipes!")
        
    except Exception as e:
        print(f"Error loading data: {e}")

# API Endpoints
@app.route('/api/recipes', methods=['GET'])
def get_recipes():
    page = int(request.args.get('page', 1))
    limit = int(request.args.get('limit', 10))
    offset = (page - 1) * limit
    
    conn = get_db_connection()
    
    # Get total count
    total = conn.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
    
    # Get paginated data
    recipes = conn.execute("""
        SELECT * FROM recipes 
        ORDER BY rating DESC NULLS LAST 
        LIMIT ? OFFSET ?
    """, (limit, offset)).fetchall()
    
    conn.close()
    
    # Convert rows to dictionaries
    recipes_list = [dict(recipe) for recipe in recipes]
    
    return jsonify({
        'page': page,
        'limit': limit,
        'total': total,
        'total_pages': math.ceil(total / limit),
        'data': recipes_list
    })

@app.route('/api/recipes/search', methods=['GET'])
def search_recipes():
    filters = []
    params = []
    
    # Process filters
    calories = request.args.get('calories')
    if calories:
        try:
            calorie_value = float(calories.replace('<=', '').replace('>=', '').replace('<', '').replace('>', ''))
            if calories.startswith('<='):
                filters.append("json_extract(nutrients, '$.calories') <= ?")
            elif calories.startswith('>='):
                filters.append("json_extract(nutrients, '$.calories') >= ?")
            elif calories.startswith('<'):
                filters.append("json_extract(nutrients, '$.calories') < ?")
            elif calories.startswith('>'):
                filters.append("json_extract(nutrients, '$.calories') > ?")
            else:
                filters.append("json_extract(nutrients, '$.calories') = ?")
            params.append(calorie_value)
        except ValueError:
            pass
    
    title = request.args.get('title')
    if title:
        filters.append("title LIKE ?")
        params.append(f'%{title}%')
    
    cuisine = request.args.get('cuisine')
    if cuisine:
        filters.append("cuisine = ?")
        params.append(cuisine)
    
    total_time = request.args.get('total_time')
    if total_time:
        try:
            time_value = int(total_time.replace('<=', '').replace('>=', '').replace('<', '').replace('>', ''))
            if total_time.startswith('<='):
                filters.append("total_time <= ?")
            elif total_time.startswith('>='):
                filters.append("total_time >= ?")
            elif total_time.startswith('<'):
                filters.append("total_time < ?")
            elif total_time.startswith('>'):
                filters.append("total_time > ?")
            else:
                filters.append("total_time = ?")
            params.append(time_value)
        except ValueError:
            pass
    
    rating = request.args.get('rating')
    if rating:
        try:
            rating_value = float(rating.replace('<=', '').replace('>=', '').replace('<', '').replace('>', ''))
            if rating.startswith('<='):
                filters.append("rating <= ?")
            elif rating.startswith('>='):
                filters.append("rating >= ?")
            elif rating.startswith('<'):
                filters.append("rating < ?")
            elif rating.startswith('>'):
                filters.append("rating > ?")
            else:
                filters.append("rating = ?")
            params.append(rating_value)
        except ValueError:
            pass
    
    # Build query
    where_clause = " AND ".join(filters) if filters else "1=1"
    query = f"SELECT * FROM recipes WHERE {where_clause}"
    
    conn = get_db_connection()
    recipes = conn.execute(query, params).fetchall()
    conn.close()
    
    # Convert rows to dictionaries
    recipes_list = [dict(recipe) for recipe in recipes]
    
    return jsonify({'data': recipes_list})

@app.route('/api/recipes/<int:recipe_id>', methods=['GET'])
def get_recipe(recipe_id):
    conn = get_db_connection()
    recipe = conn.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    conn.close()
    
    if recipe:
        return jsonify(dict(recipe))
    else:
        return jsonify({'error': 'Recipe not found'}), 404

@app.route('/api/health', methods=['GET'])
def health_check():
    try:
        conn = get_db_connection()
        conn.execute("SELECT 1")
        conn.close()
        return jsonify({"status": "healthy", "database": "connected"})
    except Exception as e:
        return jsonify({"status": "unhealthy", "database": "disconnected", "error": str(e)}), 500

if __name__ == '__main__':
    # Initialize database
    init_db()
    
    # Load data from JSON file
    load_recipes_from_json('US_recipes.json')
    
    # Run the Flask app
    app.run(debug=True, host='0.0.0.0')