import './App.css'

function App() {
  const handleClick = () => {
    alert('React is working!')
  }

  return (
    <main className="page">
      <div className="card">
        <h1>Hello World!</h1>
        <h2>CS348 Project - Stage 1</h2>
        <p>Built with React, Flask, Python, and SQLAlchemy</p>
        <button type="button" onClick={handleClick}>
          Test React
        </button>
      </div>
    </main>
  )
}

export default App
