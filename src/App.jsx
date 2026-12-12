import { useEffect, useMemo, useState } from "react";
import { ArrowDownUp, Bookmark, BookOpen, ChevronRight, Heart, MessageCircle, Search, Sparkles, Star, TrendingUp } from "lucide-react";

const API = import.meta.env.VITE_API_URL || "";
const starterQuery = "literary fiction";

async function searchOpenLibrary(query) {
  const response = await fetch(
    `https://openlibrary.org/search.json?q=${encodeURIComponent(query)}&limit=20&fields=key,title,author_name,first_publish_year,cover_i`,
  );
  if (!response.ok) throw new Error("Open Library search failed.");
  const data = await response.json();
  return {
    items: (data.docs || []).map(item => ({
      id: item.key?.replace(/^\/works\//, "") || item.title,
      title: item.title || "Untitled",
      authors: item.author_name || [],
      description: "",
      year: item.first_publish_year || "",
      rating: null,
      ratings_count: 0,
      cover: item.cover_i ? `https://covers.openlibrary.org/b/id/${item.cover_i}-M.jpg` : "",
      source: "Open Library",
      external_url: item.key ? `https://openlibrary.org${item.key}` : "",
    })),
    source: "Open Library",
  };
}

function normalizeGoogleBook(item) {
  const info = item.volumeInfo || {};
  return {
    id: item.id, title: info.title || "Untitled", authors: info.authors || [],
    description: (info.description || "").replace(/<[^>]*>/g, "").slice(0, 1000),
    year: (info.publishedDate || "").slice(0, 4), rating: info.averageRating,
    ratings_count: info.ratingsCount || 0,
    cover: (info.imageLinks?.thumbnail || "").replace("http://", "https://"),
    source: "Google Books", external_url: info.infoLink || ""
  };
}

async function findBooks(query) {
  if (API) {
    try {
      const response = await fetch(`${API}/api/books/search?q=${encodeURIComponent(query)}`);
      if (response.ok) {
        const data = await response.json();
        if (data.items?.length) return data;
      }
    } catch { /* continue to the public catalogs when the API is unavailable */ }
  }

  try {
    const response = await fetch(`https://www.googleapis.com/books/v1/volumes?q=${encodeURIComponent(query)}&maxResults=20&printType=books`);
    if (response.ok) {
      const data = await response.json();
      if (data.items?.length) {
        return { items: data.items.map(normalizeGoogleBook), source: "Google Books" };
      }
    }
  } catch { /* try Open Library if Google Books is unavailable */ }

  try {
    return await searchOpenLibrary(query);
  } catch {
    throw new Error("Book catalogs are temporarily unavailable. Try again shortly.");
  }
}

async function findNewReleases(year) {
  if (API) {
    try {
      const response = await fetch(`${API}/api/books/new-releases?year=${year}`);
      if (response.ok) {
        const data = await response.json();
        if (data.items?.length) return data;
      }
    } catch { /* use public catalogs if the API is unavailable */ }
  }

  try {
    const response = await fetch(`https://www.googleapis.com/books/v1/volumes?q=subject%3Afiction&maxResults=40&orderBy=newest&printType=books`);
    if (response.ok) {
      const data = await response.json();
      const items = (data.items || []).map(normalizeGoogleBook).filter(book => book.year === String(year));
      if (items.length) return { items, source: "Google Books", year };
    }
  } catch { /* try Open Library if Google Books is unavailable */ }

  const response = await fetch(`https://openlibrary.org/search.json?q=first_publish_year%3A${year}%20AND%20subject%3Afiction&sort=new&limit=40&fields=key,title,author_name,first_publish_year,cover_i`);
  if (!response.ok) throw new Error("Book catalogs are temporarily unavailable. Try again shortly.");
  const data = await response.json();
  const items = (data.docs || []).filter(item => String(item.first_publish_year) === String(year)).map(item => ({
    id: item.key?.replace(/^\/works\//, "") || item.title,
    title: item.title || "Untitled",
    authors: item.author_name || [],
    description: "",
    year: item.first_publish_year || "",
    rating: null,
    ratings_count: 0,
    cover: item.cover_i ? `https://covers.openlibrary.org/b/id/${item.cover_i}-M.jpg` : "",
    source: "Open Library",
    external_url: item.key ? `https://openlibrary.org${item.key}` : "",
  }));
  return { items, source: "Open Library", year };
}

function localKey(bookId) { return `folio-reviews-${bookId}`; }
function loadLocalReviews(bookId) { return JSON.parse(localStorage.getItem(localKey(bookId)) || "[]"); }
function saveLocalReviews(bookId, items) { localStorage.setItem(localKey(bookId), JSON.stringify(items)); }
function visitorKey() {
  let key = localStorage.getItem("folio-visitor");
  if (!key) { key = crypto.randomUUID(); localStorage.setItem("folio-visitor", key); }
  return key;
}

function BookCard({ book, active, onSelect, onSave }) {
  return <button className={`book-card ${active ? "selected" : ""}`} onClick={() => onSelect(book)}>
    <div className="cover-wrap"><img src={book.cover || "./cover-placeholder.svg"} onError={e => { e.currentTarget.src = "./cover-placeholder.svg"; }} alt="" /><span className="rating-badge"><Star size={13} fill="currentColor" /> {book.rating || "—"}</span></div>
    <h3>{book.title}</h3><p>{book.authors?.join(", ") || "Unknown author"}</p><small>{book.year || "Publication year unavailable"}</small>
    <span className="save-button" onClick={e => { e.stopPropagation(); onSave(book); }} aria-label="Save book"><Bookmark size={16} /></span>
  </button>;
}

function App() {
  const [query, setQuery] = useState(starterQuery);
  const [books, setBooks] = useState([]);
  const [selected, setSelected] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [tab, setTab] = useState("discover");
  const [sortMode, setSortMode] = useState("rating");
  const [reviews, setReviews] = useState([]);
  const [reviewText, setReviewText] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [saved, setSaved] = useState(() => JSON.parse(localStorage.getItem("folio-saved") || "[]"));
  const [insight, setInsight] = useState("");
  const [ageBand, setAgeBand] = useState("");
  const [rating, setRating] = useState(5);

  const load = async (term = query) => {
    setTab("discover"); setLoading(true); setError("");
    try { const data = await findBooks(term); setBooks(data.items || []); setSelected(data.items?.[0] || null); }
    catch (e) { setError(e.message); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(starterQuery); }, []);
  useEffect(() => {
    if (!selected) return;
    fetch(`${API}/api/books/${encodeURIComponent(selected.id)}/reviews`)
      .then(async response => response.ok ? response.json() : loadLocalReviews(selected.id))
      .then(setReviews)
      .catch(() => setReviews(loadLocalReviews(selected.id)));
  }, [selected]);

  const currentYear = new Date().getFullYear();
  const ageStats = useMemo(() => {
    const groups = {};
    for (const review of reviews) {
      if (review.age_band && review.created_at?.slice(0, 4) === String(currentYear - 1)) {
        groups[review.age_band] = (groups[review.age_band] || 0) + 1;
      }
    }
    return groups;
  }, [reviews, currentYear]);
  const save = book => {
    const next = saved.some(item => item.id === book.id) ? saved.filter(item => item.id !== book.id) : [...saved, book];
    setSaved(next); localStorage.setItem("folio-saved", JSON.stringify(next));
  };
  const submitReview = async e => {
    e.preventDefault();
    if (!selected || !reviewText.trim() || !displayName.trim()) return;
    const payload = {
      display_name: displayName, text: reviewText, rating: Number(rating), age_band: ageBand || null,
      external_rating: selected.rating || null, ratings_count: selected.ratings_count || 0,
      publication_year: Number(selected.year) || null, created_at: new Date().toISOString(), reactions: 0
    };
    try {
      const response = await fetch(`${API}/api/books/${encodeURIComponent(selected.id)}/reviews`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
      });
      if (response.ok) {
        const result = await response.json(); setReviews(current => [result, ...current]);
      } else {
        const next = [payload, ...loadLocalReviews(selected.id)]; saveLocalReviews(selected.id, next); setReviews(next);
        setError("Review saved in this browser only. Start the API for shared community reviews.");
      }
    } catch {
      const next = [payload, ...loadLocalReviews(selected.id)]; saveLocalReviews(selected.id, next); setReviews(next);
      setError("Review saved in this browser only. Start the API for shared community reviews.");
    }
    setReviewText("");
  };
  const react = async review => {
    if (!review.id) {
      const next = reviews.map(item => item === review ? { ...item, reactions: (item.reactions || 0) + 1 } : item);
      saveLocalReviews(selected.id, next); setReviews(next); return;
    }
    try {
      const response = await fetch(`${API}/api/reviews/${review.id}/reactions`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reaction: "helpful", actor_key: visitorKey() })
      });
      if (response.ok) {
        const counts = await response.json();
        setReviews(items => items.map(item => item.id === review.id ? { ...item, reactions: counts.helpful || 0 } : item));
      }
    } catch { setError("Reaction could not be shared because the community API is unavailable."); }
  };
  const loadBestsellers = async () => {
    setLoading(true); setError("");
    try {
      const response = await fetch(`${API}/api/books/bestsellers`);
      if (!response.ok) throw new Error();
      const data = await response.json();
      setBooks(data.items || []); setSelected(data.items?.[0] || null);
      if (!data.available) setError("Official bestseller lists need an authorized NYT Books API key on the backend. Search results and reader ratings are not bestseller rankings.");
    } catch {
      setBooks([]); setSelected(null);
      setError("Official bestseller lists need an authorized NYT Books API key on the backend. Google Books ratings are not bestseller rankings.");
    } finally { setLoading(false); }
  };
  const loadNewReleases = async (year = new Date().getFullYear()) => {
    setTab("new-releases"); setSortMode("newest"); setLoading(true); setError("");
    try {
      const data = await findNewReleases(year);
      setBooks(data.items || []); setSelected(data.items?.[0] || null);
      if (!data.items?.length) setError(`No ${year} publication-year listings are available from the connected book catalogs yet.`);
    } catch (e) {
      setBooks([]); setSelected(null); setError(e.message);
    } finally { setLoading(false); }
  };
  const recommend = async () => {
    if (!selected) return;
    setInsight("Building a spoiler-free guide...");
    try {
      const response = await fetch(`${API}/api/books/guide`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: selected.title, authors: selected.authors, description: selected.description }) });
      if (!response.ok) throw new Error("Reading guide API is unavailable.");
      const data = await response.json();
      setInsight(`${data.mode === "ai" ? "AI spoiler-free guide" : "Quick catalog-based guide"}\n${data.text || "No guide was returned."}`);
    } catch {
      setInsight(`Quick spoiler-free guide for ${selected.title}\nNotice what each main character wants, how their choices change, and which questions the ending leaves open. This is a general reading prompt, not an AI analysis of the book. Connect the Folio API and configure OPENAI_API_KEY for an AI-generated guide.`);
    }
  };
  const runSearch = e => { e.preventDefault(); if (query.trim()) load(query.trim()); };
  const displayBooks = useMemo(() => [...books].sort((left, right) => {
    if (tab === "bestsellers") return (left.rank || Infinity) - (right.rank || Infinity);
    if (sortMode === "newest") return String(right.year || "").localeCompare(String(left.year || ""));
    return (right.rating || 0) - (left.rating || 0) || (right.ratings_count || 0) - (left.ratings_count || 0);
  }), [books, sortMode, tab]);

  return <div className="app-shell">
    <header className="topbar"><a className="wordmark" href="#"><span className="mark"><BookOpen size={19} /></span>folio<span className="wordmark-dot">.</span></a><nav><button className={tab === "discover" ? "nav-active" : ""} onClick={() => { setTab("discover"); load(); }}>Discover</button><button className={tab === "bestsellers" ? "nav-active" : ""} onClick={() => { setTab("bestsellers"); loadBestsellers(); }}>Best sellers</button><button className={tab === "community" ? "nav-active" : ""} onClick={() => { setTab("community"); document.querySelector(".side-column")?.scrollIntoView({ behavior: "smooth" }); }}>Community</button></nav><button className="profile-chip" onClick={() => document.querySelector("#review-name")?.focus()}><span>SR</span> Reader profile</button></header>
    <main>
      <section className="welcome">
        <div><p className="overline"><Sparkles size={14} /> YOUR NEXT CHAPTER STARTS HERE</p><h1>Stories worth<br/><i>getting lost in.</i></h1><p className="welcome-copy">Find your next favorite from reader-loved novels, trusted ratings, and fresh recommendations.</p>
        <form className="search-bar" onSubmit={runSearch}><Search size={19}/><input aria-label="Search books" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search title, author, or genre"/><button>Search <ChevronRight size={16}/></button></form>
        <div className="quick-tags"><span>Try:</span>{["Fantasy", "Book club picks", "Mystery"].map(item => <button key={item} onClick={() => { setQuery(item); load(item); }}>{item}</button>)}<button onClick={() => loadNewReleases(currentYear)}>{currentYear} new releases</button></div></div>
        <div className="welcome-art"><div className="art-sun"/><div className="book-stack"><div className="stack-book book-one">THE<br/>GARDEN</div><div className="stack-book book-two">A FIELD<br/>GUIDE</div><div className="stack-book book-three">WILD<br/>PLACES</div></div><div className="art-caption">a good story<br/>stays with you</div></div>
      </section>
      <section className="content-grid">
        <div className="main-column">
          <div className="section-title"><div><p className="overline">{tab === "bestsellers" ? "OFFICIAL BESTSELLER LIST" : tab === "new-releases" ? `PUBLISHED IN ${currentYear}` : "CURATED FOR YOU"}</p><h2>{tab === "bestsellers" ? "Bestsellers" : tab === "new-releases" ? `${currentYear} new releases` : "Find your next read"}</h2></div><button className="filter-button" onClick={() => setSortMode(mode => mode === "rating" ? "newest" : "rating")}><ArrowDownUp size={15}/> {sortMode === "rating" ? "Top rated" : "Newest"}</button></div>
          {error && <div className="notice">{error}</div>}
          {loading ? <div className="skeleton-row"><div/><div/><div/></div> : <div className="book-grid">{displayBooks.map(book => <BookCard key={book.id} book={book} active={selected?.id === book.id} onSelect={setSelected} onSave={save}/>)}</div>}
          <div className="source-note">Catalog and ratings from Google Books / Open Library. Bestseller data is marked separately when an authorized list source is configured.</div>
        </div>
        <aside className="side-column">
          <div className="side-heading"><div><p className="overline">YOUR BOOK CLUB</p><h2>Reader notes</h2></div><MessageCircle size={19}/></div>
          {selected && <div className="selected-book"><img src={selected.cover || "./cover-placeholder.svg"} alt=""/><div><strong>{selected.title}</strong><span>{selected.authors?.join(", ")}</span><small>{selected.rating ? `${selected.rating} average · ${selected.ratings_count || 0} ratings` : "External rating not listed"}</small>{selected.external_url && <a className="source-link" href={selected.external_url} target="_blank" rel="noreferrer">View catalog record</a>}</div></div>}
          <button className="ai-button" onClick={recommend} disabled={!selected}><Sparkles size={16}/> Create spoiler-free guide</button>
          {insight && <div className="ai-insight" role="status">{insight}</div>}
          <form className="review-form" onSubmit={submitReview}><label id="review-name-label">Join the conversation</label><input id="review-name" placeholder="Your display name" value={displayName} onChange={e => setDisplayName(e.target.value)} required/><select aria-label="Your rating" value={rating} onChange={e => setRating(e.target.value)}>{[5,4,3,2,1].map(value => <option key={value} value={value}>{value} star{value > 1 ? "s" : ""}</option>)}</select><select aria-label="Optional age range" value={ageBand} onChange={e => setAgeBand(e.target.value)}><option value="">Age range (optional)</option><option value="18_24">18–24</option><option value="25_34">25–34</option><option value="35_44">35–44</option><option value="45_54">45–54</option><option value="55_plus">55+</option></select><textarea placeholder="Share a spoiler-free thought..." value={reviewText} onChange={e => setReviewText(e.target.value)} required/><button type="submit">Post review <ChevronRight size={15}/></button></form>
          <div className="review-feed">{reviews.length ? reviews.map((review, index) => <Review key={review.id || index} review={review} onReact={() => react(review)} />) : <p className="empty-note">No community reviews yet. Be the first to share what you thought.</p>}</div>
          <div className="demographics"><div><TrendingUp size={15}/><strong>Reader snapshot · {currentYear - 1}</strong></div><p>Age ranges voluntarily shared on this app during {currentYear - 1}. These are platform-specific counts, not a public demographic dataset.</p>{Object.entries(ageStats).map(([label, count]) => <span key={label}>{label.replace("_", "–")}: {count}</span>)}</div>
        </aside>
      </section>
    </main>
    <footer><span>folio. A thoughtful corner for readers.</span><span>Open catalog data · community-created reviews</span></footer>
  </div>;
}

function Review({ review, onReact }) {
  return <article className="review"><div className="review-top"><span className="avatar">{review.display_name?.slice(0, 1).toUpperCase()}</span><div><strong>{review.display_name}</strong><small>{new Date(review.created_at).toLocaleDateString()}</small></div><span className="review-stars">{"★".repeat(review.rating || 5)}</span></div><p>{review.text}</p><button className="reaction" onClick={onReact}><Heart size={14}/> {review.reactions || 0} helpful</button></article>;
}

export default App;
