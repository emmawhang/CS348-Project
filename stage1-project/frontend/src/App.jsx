import { useCallback, useEffect, useRef, useState } from 'react'
import './App.css'

const emptyFilters = { customer_id: '', category_id: '', status: '', date_from: '', date_to: '', min_total: '', max_total: '' }
const emptyForm = {
  customer_id: '',
  item_type: '',
  item_id: '',
  quantity: 1,
  status: 'Placed',
}

async function getJson(url, options) {
  let response
  try {
    response = await fetch(url, options)
  } catch {
    throw new Error('Cannot reach the API. Check that Flask and the Vite dev server are running.')
  }
  const body = await response.text()
  let data
  try {
    data = JSON.parse(body)
  } catch {
    throw new Error(`The API returned ${body.trim() ? 'a non-JSON' : 'an empty'} response (HTTP ${response.status}). Check the backend terminal and restart the Vite dev server.`)
  }
  if (!response.ok) {
    throw new Error(data.error || `Request failed (${response.status})`)
  }
  return data
}

function App() {
  const [options, setOptions] = useState({
    customers: [],
    categories: [],
    drinks: [],
    foods: [],
    statuses: [],
    item_types: [],
  })
  const [menu, setMenu] = useState({ drinks: [], foods: [] })
  const [orders, setOrders] = useState([])
  const [filters, setFilters] = useState(emptyFilters)
  const [form, setForm] = useState(emptyForm)
  const [editingId, setEditingId] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const reportRequest = useRef(0)

  const loadData = useCallback(async () => {
    try {
      const [menuData, optionData] = await Promise.all([
        getJson('/api/menu'),
        getJson('/api/options'),
      ])
      setError('')
      setMenu(menuData)
      setOptions(optionData)
    } catch (requestError) {
      setError(`Could not load menu data. ${requestError.message}`)
    }
  }, [])

  const loadOrders = useCallback(async () => {
    const requestId = ++reportRequest.current
    try {
      const query = new URLSearchParams(
        Object.entries(filters).filter(([, value]) => value),
      )
      const rows = await getJson(`/api/orders?${query}`)
      if (requestId !== reportRequest.current) return
      setError('')
      setOrders(rows)
    } catch (requestError) {
      if (requestId !== reportRequest.current) return
      setOrders([])
      setError(`Could not load orders. ${requestError.message}`)
    } finally {
      if (requestId === reportRequest.current) setLoading(false)
    }
  }, [filters])

  useEffect(() => {
    // Fetch database options on mount; state changes occur after the network response.
    // oxlint-disable-next-line react/set-state-in-effect
    loadData()
  }, [loadData])

  useEffect(() => {
    // Synchronize the report with its server-side filters asynchronously.
    // oxlint-disable-next-line react/set-state-in-effect
    loadOrders()
  }, [loadOrders])

  const refresh = async (successMessage) => {
    await Promise.all([loadData(), loadOrders()])
    setMessage(successMessage)
  }

  const changeForm = (event) => {
    setForm({ ...form, [event.target.name]: event.target.value })
  }

  const saveOrder = async (event) => {
    event.preventDefault()
    setError('')
    try {
      const url = editingId ? `/api/orders/${editingId}` : '/api/orders'
      await getJson(url, {
        method: editingId ? 'PUT' : 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...form, quantity: Number(form.quantity) }),
      })
      setForm(emptyForm)
      setEditingId(null)
      await refresh(editingId ? 'Order updated.' : 'Order inserted.')
    } catch (requestError) {
      setError(`Could not save order. ${requestError.message}`)
    }
  }

  const editOrder = (order) => {
    setForm({
      customer_id: order.customer_id,
      item_type: order.food_id ? 'food' : 'drink',
      item_id: order.food_id || order.drink_id,
      quantity: order.quantity,
      status: order.status,
    })
    setEditingId(order.order_id)
    setMessage('')
  }

  const deleteOrder = async (orderId) => {
    setError('')
    try {
      await getJson(`/api/orders/${orderId}`, { method: 'DELETE' })
      await refresh('Order deleted.')
    } catch (requestError) {
      setError(`Could not delete order. ${requestError.message}`)
    }
  }

  const visibleItems = form.item_type === 'food' ? options.foods : options.drinks

  return (
    <main className="page">
      <header className="page-header">
        <div>
          <p className="eyebrow">CS348 · Stage 2</p>
          <h1>Coffee Shop Orders</h1>
          <p>Manage menu orders and view a live SQLite report.</p>
        </div>
        <button className="secondary" onClick={() => refresh("Database data refreshed.")}>Refresh data</button>
      </header>

      {error && <div className="alert error">{error}</div>}
      {message && <div className="alert success">{message}</div>}

      <section className="panel menu-panel">
        <div className="section-heading">
          <div>
            <p className="section-label">Available now</p>
            <h2>Menu</h2>
          </div>
          <span className="record-count">
            {menu.drinks.length + menu.foods.length} items
          </span>
        </div>
        <div className="menu-grid">
          <div className="menu-column">
            <h3>Drinks</h3>
            {menu.drinks.length ? (
              menu.drinks.map((item) => (
                <div className="menu-item" key={item.drink_id}>
                  <span>{item.name}</span>
                  <strong>${Number(item.price).toFixed(2)}</strong>
                </div>
              ))
            ) : <p className="muted">No drinks found.</p>}
          </div>
          <div className="menu-column">
            <h3>Food</h3>
            {menu.foods.length ? (
              menu.foods.map((item) => (
                <div className="menu-item" key={item.food_id}>
                  <span>{item.name}</span>
                  <strong>${Number(item.price).toFixed(2)}</strong>
                </div>
              ))
            ) : <p className="muted">No food found.</p>}
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="section-heading">
          <div>
            <p className="section-label">Order management</p>
            <h2>{editingId ? 'Update order' : 'Insert an order'}</h2>
          </div>
        </div>
        <form className="order-form" onSubmit={saveOrder}>
          <label>
            <span>1. Customer</span>
            <select name="customer_id" value={form.customer_id} onChange={changeForm} required>
              <option value="">Select customer</option>
              {options.customers.map((item) => (
                <option key={item.customer_id} value={item.customer_id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label>
            <span>2. Item category</span>
            <select
              name="item_type"
              required
              value={form.item_type}
              onChange={(event) => setForm({ ...form, item_type: event.target.value, item_id: '' })}
            >
              <option value="">Select item type</option>
              {options.item_types.map((type) => <option key={type.name} value={type.name}>{type.label}</option>)}
            </select>
          </label>
          <label>
            <span>3. Item</span>
            <select name="item_id" value={form.item_id} onChange={changeForm} required>
              <option value="">Select {form.item_type}</option>
              {visibleItems.map((item) => (
                <option
                  key={form.item_type === 'food' ? item.food_id : item.drink_id}
                  value={form.item_type === 'food' ? item.food_id : item.drink_id}
                >
                  {item.name} (${Number(item.price).toFixed(2)})
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>4. Quantity</span>
            <input name="quantity" type="number" min="1" step="1" value={form.quantity} onChange={changeForm} required />
          </label>
          {editingId && <label>
            <span>5. Status</span>
            <select name="status" value={form.status} onChange={changeForm} required>
              <option value="">Select status</option>
              {options.statuses.map(({ name }) => <option key={name}>{name}</option>)}
            </select>
          </label>}
          <div className="form-actions">
            <button type="submit">{editingId ? 'Save update' : 'Insert order'}</button>
            {editingId && (
              <button type="button" className="secondary" onClick={() => {
                setEditingId(null)
                setForm(emptyForm)
              }}>Cancel</button>
            )}
          </div>
        </form>
      </section>

      <section className="panel report-panel">
        <div className="section-heading report-heading">
          <div>
            <p className="section-label">Live database results</p>
            <h2>Order report</h2>
          </div>
          <button className="secondary" onClick={() => setFilters(emptyFilters)}>
            Clear filters
          </button>
        </div>
        <div className="filters">
          <label>Customer<select value={filters.customer_id} onChange={(event) => setFilters({ ...filters, customer_id: event.target.value })}><option value="">All customers</option>{options.customers.map((item) => <option key={item.customer_id} value={item.customer_id}>{item.name}</option>)}</select></label>
          <label>Category<select value={filters.category_id} onChange={(event) => setFilters({ ...filters, category_id: event.target.value })}><option value="">All categories</option>{options.categories.map((item) => <option key={item.category_id} value={item.category_id}>{item.name}</option>)}</select></label>
          <label>Status<select value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}><option value="">All statuses</option>{options.statuses.map(({ name }) => <option key={name}>{name}</option>)}</select></label>
          <label>From date<input type="date" value={filters.date_from} onChange={(event) => setFilters({ ...filters, date_from: event.target.value })} /></label>
          <label>Through date<input type="date" value={filters.date_to} onChange={(event) => setFilters({ ...filters, date_to: event.target.value })} /></label>
          <label>Minimum total ($)<input type="number" min="0" step="0.01" value={filters.min_total} onChange={(event) => setFilters({ ...filters, min_total: event.target.value })} /></label>
          <label>Maximum total ($)<input type="number" min="0" step="0.01" value={filters.max_total} onChange={(event) => setFilters({ ...filters, max_total: event.target.value })} /></label>
        </div>
        <p className="muted">{orders.length} matching orders · Total ${orders.reduce((sum, order) => sum + Number(order.total), 0).toFixed(2)}. Ranges include both endpoints.</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Order</th><th>Date</th><th>Customer</th><th>Item</th><th>Qty.</th><th>Status</th><th>Total</th><th>Actions</th></tr></thead>
            <tbody>
              {orders.map((order) => (
                <tr key={order.order_id}>
                  <td className="order-number">#{order.order_id}</td>
                  <td>{order.order_date}</td>
                  <td>{order.customer_name}</td>
                  <td>{order.item_name}</td>
                  <td>{order.quantity}</td>
                  <td><span className="status">{order.status}</span></td>
                  <td className="price">${Number(order.total).toFixed(2)}</td>
                  <td className="actions"><button className="link-button" onClick={() => editOrder(order)}>Edit</button><button className="link-button delete" onClick={() => deleteOrder(order.order_id)}>Delete</button></td>
                </tr>
              ))}
              {!loading && orders.length === 0 && <tr><td colSpan="8" className="empty">No orders match these filters.</td></tr>}
              {loading && <tr><td colSpan="8" className="empty">Loading orders...</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
    </main>
  )
}

export default App
