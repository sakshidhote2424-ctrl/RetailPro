import mysql.connector
from dotenv import load_dotenv
import os

# Load environment variables
load_dotenv()

# Function to connect Python with MySQL
def get_db_connection():

    connection = mysql.connector.connect(
        host=os.getenv("DB_HOST", "127.0.0.1"),
        user=os.getenv("DB_USER", "root"),
        password=os.getenv("DB_PASSWORD", ""),
        database=os.getenv("DB_NAME", "retail_management"),
        port=int(os.getenv("DB_PORT", "3306"))
    )

    return connection