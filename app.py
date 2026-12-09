from flask import Flask
import flask_cors

app = Flask(__name__)
flask_cors.CORS(app)

@app.route('/api/health')
def health():
    return 'OK', 200

if __name__ == '__main__':
    app.run()
