from flask import Flask, jsonify, request
from flask_cors import CORS
import mysql.connector

app = Flask(__name__)
CORS(app)

db_config = {
    "host": "localhost",
    "user": "root",
    "password": "D1008lucky@1",
    "database": "sakila"
}

@app.route("/api/top5-films")
def top5_films():
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)
    query = """
        SELECT f.film_id, f.title, COUNT(r.rental_id) AS rental_count
        FROM film f
        JOIN inventory i ON f.film_id = i.film_id
        JOIN rental r ON i.inventory_id = r.inventory_id
        GROUP BY f.film_id
        ORDER BY rental_count DESC
        LIMIT 5;
    """
    cursor.execute(query)
    results = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(results)

@app.route("/api/film/<int:film_id>")
def film_details(film_id):
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT f.film_id, f.title, f.description, f.release_year, f.language_id,
               f.length, f.rating, f.rental_duration, f.rental_rate,
               f.replacement_cost, l.name AS language
        FROM film f
        JOIN language l ON f.language_id = l.language_id
        WHERE f.film_id = %s
    """, (film_id,))
    film = cursor.fetchone()

    cursor.execute("""
        SELECT c.name AS genre
        FROM category c
        JOIN film_category fc ON c.category_id = fc.category_id
        WHERE fc.film_id = %s
    """, (film_id,))
    genres = cursor.fetchall()
    film["genre"] = ", ".join([g["genre"] for g in genres]) if genres else ""

    cursor.execute("""
        SELECT COUNT(r.rental_id) AS rental_count
        FROM inventory i
        LEFT JOIN rental r ON i.inventory_id = r.inventory_id
        WHERE i.film_id = %s
    """, (film_id,))
    film["rental_count"] = cursor.fetchone()["rental_count"]

    cursor.close()
    connection.close()
    return jsonify(film)

@app.route("/api/search-films")
def search_films():
    q = request.args.get("q", "").strip()
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    words = q.split()
    actor_conditions = []
    params = []
    for word in words:
        actor_conditions.append("(a.first_name LIKE %s OR a.last_name LIKE %s)")
        params.extend([f"%{word}%", f"%{word}%"])

    where_clause = " OR ".join(actor_conditions)
    query = f"""
        SELECT f.film_id, f.title,
               COUNT(DISTINCT r.rental_id) AS rental_count
        FROM film f
        LEFT JOIN film_actor fa ON f.film_id = fa.film_id
        LEFT JOIN actor a ON fa.actor_id = a.actor_id
        LEFT JOIN film_category fc ON f.film_id = fc.film_id
        LEFT JOIN category c ON fc.category_id = c.category_id
        LEFT JOIN inventory i ON f.film_id = i.film_id
        LEFT JOIN rental r ON i.inventory_id = r.inventory_id
        WHERE f.title LIKE %s
           OR c.name LIKE %s
           {f" OR ({where_clause})" if words else ""}
        GROUP BY f.film_id, f.title
        ORDER BY rental_count DESC
    """
    params = [f"%{q}%", f"%{q}%"] + params

    cursor.execute(query, params)
    results = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(results)

@app.route("/api/rent-film", methods=["POST"])
def rent_film():
    data = request.json
    film_id = data.get("film_id")
    customer_id = data.get("customer_id")

    if not film_id or not customer_id:
        return jsonify({"error": "film_id and customer_id are required"}), 400

    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT inventory_id
            FROM inventory
            WHERE film_id = %s
            AND inventory_id NOT IN (
                SELECT inventory_id
                FROM rental
                WHERE return_date IS NULL
            )
            LIMIT 1
        """, (film_id,))
        inventory = cursor.fetchone()
        if not inventory:
            return jsonify({"error": "No available copies"}), 400

        inventory_id = inventory["inventory_id"]

        cursor.execute("""
            INSERT INTO rental (rental_date, inventory_id, customer_id, return_date, staff_id)
            VALUES (NOW(), %s, %s, NULL, 1)
        """, (inventory_id, customer_id))
        connection.commit()
        rental_id = cursor.lastrowid

    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()
        connection.close()

    return jsonify({"message": "Film rented successfully", "rental_id": rental_id})

@app.route("/api/top5-actors")
def top5_actors():
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT a.actor_id, a.first_name, a.last_name, COUNT(fa.film_id) AS movie_count
        FROM actor a
        JOIN film_actor fa ON a.actor_id = fa.actor_id
        GROUP BY a.actor_id
        ORDER BY movie_count DESC
        LIMIT 5;
    """)
    results = cursor.fetchall()
    cursor.close()
    connection.close()
    return jsonify(results)

@app.route("/api/actor/<int:actor_id>")
def actor_details(actor_id):
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT * FROM actor WHERE actor_id = %s", (actor_id,))
    actor = cursor.fetchone()

    cursor.execute("""
        SELECT f.film_id, f.title, COUNT(r.rental_id) AS rental_count
        FROM film f
        JOIN film_actor fa ON f.film_id = fa.film_id
        JOIN inventory i ON f.film_id = i.film_id
        JOIN rental r ON i.inventory_id = r.inventory_id
        WHERE fa.actor_id = %s
        GROUP BY f.film_id
        ORDER BY rental_count DESC
        LIMIT 5;
    """, (actor_id,))
    top_films = cursor.fetchall()

    cursor.close()
    connection.close()
    return jsonify({"actor": actor, "top_films": top_films})


@app.route('/api/customers')
def get_customers():
    page = int(request.args.get('page', 1))
    per_page = 10
    offset = (page - 1) * per_page
    search = request.args.get('search', '').strip()

    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    count_query = "SELECT COUNT(*) AS total FROM customer c WHERE c.active = 1"
    data_query = """
        SELECT c.customer_id, c.first_name, c.last_name, c.email, a.address
        FROM customer c
        JOIN address a ON c.address_id = a.address_id
        WHERE c.active = 1
    """

    params = []
    if search:
        if search.isdigit():
            count_query += " AND c.customer_id = %s"
            data_query += " AND c.customer_id = %s"
            params = [int(search)]
        else:
            count_query += " AND (c.first_name = %s OR c.last_name = %s)"
            data_query += " AND (c.first_name = %s OR c.last_name = %s)"
            params = [search, search]

    count_query += ";"
    data_query += " ORDER BY c.customer_id LIMIT %s OFFSET %s;"
    params += [per_page, offset]

    cursor.execute(count_query, params[:len(params)-2] if search else [])
    total_customers = cursor.fetchone()['total']
    total_pages = (total_customers + per_page - 1) // per_page

    cursor.execute(data_query, params)
    customers = cursor.fetchall()

    cursor.close()
    connection.close()

    return jsonify({"customers": customers, "total_pages": total_pages})


@app.route("/api/add-customer", methods=["POST"])
def add_customer():
    data = request.json
    first_name = data.get("first_name")
    last_name = data.get("last_name")
    email = data.get("email")

    if not first_name or not last_name or not email:
        return jsonify({"error": "first_name, last_name, and email are required"}), 400

    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            INSERT INTO customer (store_id, first_name, last_name, email, address_id, active, create_date)
            VALUES (1, %s, %s, %s, 1, 1, NOW())
        """, (first_name, last_name, email))
        connection.commit()
        customer_id = cursor.lastrowid
    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()
        connection.close()

    return jsonify({"message": "Customer added successfully", "customer_id": customer_id})

@app.route("/api/edit-customer/<int:customer_id>", methods=["PATCH"])
def edit_customer(customer_id):
    data = request.json
    first_name = data.get("first_name")
    last_name = data.get("last_name")
    email = data.get("email")

    if not first_name or not last_name or not email:
        return jsonify({"error": "first_name, last_name, and email are required"}), 400

    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            UPDATE customer
            SET first_name = %s, last_name = %s, email = %s
            WHERE customer_id = %s
        """, (first_name, last_name, email, customer_id))
        connection.commit()
    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()
        connection.close()

    return jsonify({"message": "Customer updated successfully"})

@app.route("/api/delete-customer/<int:customer_id>", methods=["PATCH"])
def delete_customer(customer_id):
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            UPDATE customer
            SET active = 0
            WHERE customer_id = %s
        """, (customer_id,))
        connection.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Customer not found"}), 404
    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()
        connection.close()

    return jsonify({"message": "Customer deleted (soft delete) successfully"})


@app.route("/api/customer/<int:customer_id>/details")
def customer_details(customer_id):
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT c.customer_id, c.first_name, c.last_name, c.email, a.address
        FROM customer c
        JOIN address a ON c.address_id = a.address_id
        WHERE c.customer_id = %s AND c.active = 1
    """, (customer_id,))
    customer = cursor.fetchone()

    if not customer:
        cursor.close()
        connection.close()
        return jsonify({"error": "Customer not found"}), 404

    cursor.execute("""
        SELECT r.rental_id, f.title, r.rental_date, r.return_date
        FROM rental r
        JOIN inventory i ON r.inventory_id = i.inventory_id
        JOIN film f ON i.film_id = f.film_id
        WHERE r.customer_id = %s
        ORDER BY r.rental_date DESC
    """, (customer_id,))
    rentals = cursor.fetchall()

    cursor.close()
    connection.close()

    customer["rentals"] = rentals
    return jsonify(customer)


@app.route("/api/rental/<int:rental_id>/return", methods=["POST"])
def return_rental(rental_id):
    connection = mysql.connector.connect(**db_config)
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            UPDATE rental
            SET return_date = NOW()
            WHERE rental_id = %s AND return_date IS NULL
        """, (rental_id,))
        connection.commit()

        if cursor.rowcount == 0:
            return jsonify({"error": "Rental not found or already returned"}), 404

    except Exception as e:
        connection.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        cursor.close()
        connection.close()

    return jsonify({"message": "Rental marked as returned"})


if __name__ == "__main__":
    app.run(debug=True)
