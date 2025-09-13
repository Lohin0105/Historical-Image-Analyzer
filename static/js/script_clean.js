document.addEventListener('DOMContentLoaded', function() {
    const fileInput = document.getElementById('fileInput');
    const uploadBtn = document.getElementById('uploadBtn');
    const loadingDiv = document.getElementById('loading');
    const resultDiv = document.getElementById('result');
    const resultImage = document.getElementById('resultImage');
    const resultTitle = document.getElementById('resultTitle');
    const resultDescription = document.getElementById('resultDescription');
    const errorDiv = document.getElementById('error');
    const preUploadLanguageSelect = document.getElementById('preUploadLanguage');
    const fileTypeBtns = document.querySelectorAll('.file-type-btn');
    // Chat elements
    const chatForm = document.querySelector('.chat-input-container');
    const chatInput = document.getElementById('chatInput');
    const sendBtn = document.getElementById('sendBtn');
    const chatMessages = document.getElementById('chatMessages');
    const chatLoading = document.getElementById('chatLoading');
    // Recent activity elements
    const recentUploadsEl = document.getElementById('recentUploads');
    const recentChatsEl = document.getElementById('recentChats');
    const recentEmptyEl = document.getElementById('recentEmpty');
    const refreshRecentBtn = document.getElementById('refreshRecentBtn');
    const clearRecentBtn = document.getElementById('clearRecentBtn');
    const tabUploadsBtn = document.getElementById('tabUploads');
    const tabChatsBtn = document.getElementById('tabChats');
    // Search elements
    const searchInput = document.getElementById('searchInput');
    const searchResults = document.getElementById('searchResults');
    // Count badges for tabs
    const countUploadsEl = document.getElementById('countUploads');
    const countChatsEl = document.getElementById('countChats');
    // Download elements
    const downloadSection = document.getElementById('downloadSection');
    const downloadBtn = document.getElementById('downloadBtn');
    // History drawer controls (global)
    const globalHistoryToggle = document.getElementById('globalHistoryToggle');
    const historyOverlay = document.getElementById('historyOverlay');
    const historyDrawer = document.getElementById('historyDrawer');
    let recentContentEl = null;
    let scrollTopBtnEl = null;
    // Avatar elements (may be absent on some pages)
    const userAvatarTop = document.getElementById('userAvatarTop');
    const drawerProfileAvatar = document.getElementById('drawerProfileAvatar');
    const drawerUserName = document.getElementById('drawerUserName');
    const drawerUserEmail = document.getElementById('drawerUserEmail');
    // Top-right profile avatar + dropdown menu
    const topRightProfileBtn = document.getElementById('topRightProfileBtn');
    const profileMenu = document.getElementById('profileMenu');
    const profileMenuHome = document.getElementById('profileMenuHome');
    const profileMenuProfile = document.getElementById('profileMenuProfile');
    const profileMenuSettings = document.getElementById('profileMenuSettings');
    const profileMenuLogout = document.getElementById('profileMenuLogout');
    const profileMenuDeactivate = document.getElementById('profileMenuDeactivate');
    
    // Global variables
    let currentContentLanguage = 'en';
    let originalAnalysisData = null;
    let currentAnalysisContext = '';
    let recentCache = { uploads: [], messages: [] };
    let currentUploadId = null;
    let pendingMessageScrollId = null;
    let pendingHighlightQuery = '';

    // ===== History Drawer Toggle (Global) =====
    function setHistoryOpen(open) {
        if (!historyDrawer) return;
        const isOpen = !!open;
        historyDrawer.classList.toggle('open', isOpen);
        historyDrawer.setAttribute('aria-hidden', (!isOpen).toString());
        if (globalHistoryToggle) {
            globalHistoryToggle.setAttribute('aria-expanded', isOpen.toString());
            globalHistoryToggle.classList.toggle('active', isOpen);
            // Hide hamburger when drawer is open
            globalHistoryToggle.classList.toggle('hidden', isOpen);
        }
        if (historyOverlay) historyOverlay.classList.toggle('active', isOpen);
        if (historyOverlay) historyOverlay.setAttribute('aria-hidden', (!isOpen).toString());
        // When opening, reset the scroll position of the recent-content pane
        if (isOpen) {
            try {
                const recentContentEl = historyDrawer.querySelector('.recent-content');
                if (recentContentEl) recentContentEl.scrollTop = 0;
            } catch (_) {}
        }
    }

    // Debug function to log menu position and visibility
    function debugMenuPosition() {
        const menu = document.getElementById('profileMenu');
        const btn = document.getElementById('topRightProfileBtn');
        if (!menu || !btn) {
            console.error('Menu or button not found');
            return;
        }
        
        const menuRect = menu.getBoundingClientRect();
        const btnRect = btn.getBoundingClientRect();
        
        console.log('Menu Debug:', {
            menu: {
                top: menuRect.top,
                right: menuRect.right,
                bottom: menuRect.bottom,
                left: menuRect.left,
                width: menuRect.width,
                height: menuRect.height,
                display: window.getComputedStyle(menu).display,
                visibility: window.getComputedStyle(menu).visibility,
                opacity: window.getComputedStyle(menu).opacity,
                zIndex: window.getComputedStyle(menu).zIndex,
                position: window.getComputedStyle(menu).position,
                transform: window.getComputedStyle(menu).transform
            },
            button: {
                top: btnRect.top,
                right: btnRect.right,
                bottom: btnRect.bottom,
                left: btnRect.left
            },
            viewport: {
                width: window.innerWidth,
                height: window.innerHeight
            }
        });
    }

    // Wait for the DOM to be fully loaded
    function initProfileMenu() {
        // Get fresh references to the elements
        const profileMenu = document.getElementById('profileMenu');
        const topRightProfileBtn = document.getElementById('topRightProfileBtn');
        
        console.log('Initializing profile menu with elements:', {
            topRightProfileBtn: topRightProfileBtn,
            profileMenu: profileMenu,
            userAvatarTop: document.getElementById('userAvatarTop')
        });

        // Top-right profile avatar dropdown behavior
        function setProfileMenuOpen(open) {
            console.log('setProfileMenuOpen called with:', open);
            if (!profileMenu || !topRightProfileBtn) {
                console.log('Profile menu elements not found');
                return;
            }
            const isOpen = !!open;
            console.log('Setting menu state - hidden:', !isOpen, 'expanded:', isOpen);
            
            // Apply the state
            profileMenu.setAttribute('aria-hidden', (!isOpen).toString());
            topRightProfileBtn.setAttribute('aria-expanded', isOpen.toString());
            
            // Force reflow/repaint
            void profileMenu.offsetHeight;
            
            // Add/remove a class for better debugging
            if (isOpen) {
                profileMenu.classList.add('profile-menu-visible');
            } else {
                profileMenu.classList.remove('profile-menu-visible');
            }
            
            // Log debug info after state change
            setTimeout(debugMenuPosition, 0);
        }
        function toggleProfileMenu() {
            console.log('toggleProfileMenu called');
            if (!profileMenu || !topRightProfileBtn) {
                console.error('Missing required elements');
                return;
            }
            const isHidden = profileMenu.getAttribute('aria-hidden') !== 'false';
            console.log('Toggling menu. Currently hidden:', isHidden);
            setProfileMenuOpen(isHidden);
        }
        // Add click handler with better debugging
        if (topRightProfileBtn && profileMenu) {
            console.log('Setting up profile menu button');
            
            // Toggle menu when clicking the profile button
            const handleProfileClick = (e) => {
                console.log('Profile button clicked');
                e.preventDefault();
                e.stopPropagation();
                const isOpen = profileMenu.getAttribute('aria-hidden') === 'false';
                setProfileMenuOpen(!isOpen);
            };
            
            // Handle menu item clicks
            const handleMenuItemClick = (e) => {
                e.stopPropagation();
                const target = e.target.closest('.profile-menu-item');
                if (!target) return;
                
                console.log('Menu item clicked:', target.id);
                setProfileMenuOpen(false);
                
                // Handle specific menu item actions
                switch(target.id) {
                    case 'profileMenuHome':
                        window.location.href = '/';
                        break;
                    case 'profileMenuProfile':
                        window.location.href = '/profile';
                        break;
                    case 'profileMenuSettings':
                        window.location.href = '/settings';
                        break;
                    case 'profileMenuLogout':
                        window.location.href = '/logout';
                        break;
                    case 'profileMenuDeactivate':
                        if (confirm('Are you sure you want to deactivate your account?')) {
                            // Add deactivation logic here
                            console.log('Account deactivation requested');
                        }
                        break;
                }
            };
            
            // Add event listeners
            topRightProfileBtn.addEventListener('click', handleProfileClick);
            profileMenu.addEventListener('click', handleMenuItemClick);
            
            // Close when clicking outside
            document.addEventListener('click', (e) => {
                if (profileMenu.getAttribute('aria-hidden') === 'false' && 
                    !profileMenu.contains(e.target) && 
                    !topRightProfileBtn.contains(e.target)) {
                    console.log('Clicked outside, closing menu');
                    setProfileMenuOpen(false);
                }
            });
            
            // Close on Escape key
            document.addEventListener('keydown', (e) => {
                if (e.key === 'Escape' && profileMenu.getAttribute('aria-hidden') === 'false') {
                    console.log('Escape key pressed, closing menu');
                    setProfileMenuOpen(false);
                }
            });
            
            // Prevent body scroll when menu is open
            const originalOverflow = document.body.style.overflow;
            const menuObserver = new MutationObserver(() => {
                if (profileMenu.getAttribute('aria-hidden') === 'false') {
                    document.body.style.overflow = 'hidden';
                } else {
                    document.body.style.overflow = originalOverflow;
                }
            });
            
            menuObserver.observe(profileMenu, { 
                attributes: true, 
                attributeFilter: ['aria-hidden'] 
            });
            
            console.log('Profile menu initialization complete');
        } else {
            console.error('Profile button or menu not found in the DOM');
        }
    }
    
    // Initialize the profile menu when the DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initProfileMenu);
    } else {
        initProfileMenu();
    }
    // Close on outside click
    document.addEventListener('click', (e) => {
        if (!profileMenu || !topRightProfileBtn) return;
        if (profileMenu.getAttribute('aria-hidden') === 'false') {
            const within = profileMenu.contains(e.target) || topRightProfileBtn.contains(e.target);
            if (!within) setProfileMenuOpen(false);
        }
    });
    // Close on Escape
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') setProfileMenuOpen(false);
    });
    // Wire menu items to existing actions
    if (profileMenuHome) profileMenuHome.addEventListener('click', () => {
        setProfileMenuOpen(false);
        try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch (_) { window.scrollTo(0, 0); }
    });
    if (profileMenuProfile) profileMenuProfile.addEventListener('click', () => {
        setProfileMenuOpen(false);
        window.location.href = '/profile';
    });
    if (profileMenuSettings) profileMenuSettings.addEventListener('click', () => {
        setProfileMenuOpen(false);
        window.location.href = '/profile';
    });
    if (profileMenuLogout) profileMenuLogout.addEventListener('click', () => {
        setProfileMenuOpen(false);
        window.location.href = '/logout';
    });
    if (profileMenuDeactivate) profileMenuDeactivate.addEventListener('click', async () => {
        setProfileMenuOpen(false);
        const sure = confirm('Deactivate your account? This will permanently delete your data and cannot be undone.');
        if (!sure) return;
        try {
            const resp = await fetch('/account', { method: 'DELETE' });
            const data = await resp.json().catch(() => ({}));
            if (!resp.ok || data.error) throw new Error(data.error || 'Failed to delete account');
            alert('Your account has been deleted. Goodbye!');
            try { if (window.firebase && window.firebase.auth) { await window.firebase.auth().signOut(); } } catch(_){}
            try {
                const clearKeys = (store) => {
                    try {
                        const toDel = [];
                        for (let i = 0; i < store.length; i++) {
                            const k = store.key(i);
                            if (k && (k.startsWith('firebase:') || k.includes('firebase'))) toDel.push(k);
                        }
                        toDel.forEach(k => { try { store.removeItem(k); } catch(_){} });
                    } catch (_) {}
                };
                clearKeys(localStorage);
                clearKeys(sessionStorage);
            } catch(_){}
            window.location.href = '/login?logout=1';
        } catch (e) {
            alert(e.message || 'Account deletion failed.');
        }
    });

    // ===== Profile Avatar Load & Apply =====
    function setAvatar(el, url) {
        if (!el) return;
        const isImg = el.tagName && el.tagName.toLowerCase() === 'img';
        
        // Always reset classes and styles first
        el.classList.remove('hidden');
        el.style.backgroundImage = 'none';
        el.style.backgroundColor = '';
        
        if (url) {
            const withTs = url + (url.includes('?') ? '&' : '?') + 't=' + Date.now();
            if (isImg) {
                el.src = withTs;
                el.style.objectFit = 'cover';
                el.style.padding = '0';
            } else {
                el.style.backgroundImage = `url("${withTs}")`;
                el.style.backgroundSize = 'cover';
                el.style.backgroundPosition = 'center';
                el.style.backgroundColor = 'transparent';
                // Remove any inline placeholder icon children when real image is present
                try { el.innerHTML = ''; } catch (_) {}
            }
            el.classList.remove('no-image');
            el.setAttribute('aria-hidden', 'false');
        } else {
            // Show grid icon when no image is available
            el.style.background = 'rgba(15, 23, 42, 0.1)';
            el.style.borderRadius = '50%';
            el.style.display = 'flex';
            el.style.alignItems = 'center';
            el.style.justifyContent = 'center';
            el.style.overflow = 'hidden';
            el.style.color = '#64748b';
            el.style.fontSize = '18px';
            el.innerHTML = '<i class="fas fa-user"></i>';
            el.classList.add('no-image');
            el.setAttribute('aria-hidden', 'false');
        }
    }

    async function loadProfileAvatar() {
        // Only attempt when at least one avatar element exists
        if (!userAvatarTop && !drawerProfileAvatar) return;
        try {
            const resp = await fetch('/api/profile', { 
                headers: { 'Accept': 'application/json' },
                credentials: 'same-origin'
            });
            if (!resp.ok) throw new Error('Profile fetch failed');
            const data = await resp.json();
            // Support both shapes: { profile: { avatar_url } } and { avatar_url }
            const avatarUrl = (data && (data.profile && (data.profile.avatar_url || data.profile.avatar)) )
                || (data && (data.avatar_url || data.avatar))
                || '';
            // Apply to both spots; top-right remains hidden if no avatar
            setAvatar(userAvatarTop, avatarUrl || '');
            setAvatar(drawerProfileAvatar, avatarUrl || '');
        } catch (e) {
            // On error, keep avatars hidden to avoid broken images
            setAvatar(userAvatarTop, '');
            setAvatar(drawerProfileAvatar, '');
        }
    }

    if (historyDrawer) {
        // Ensure scroll-to-top button exists and is wired up
        function setupScrollTopButton() {
            try {
                recentContentEl = historyDrawer.querySelector('.recent-content');
                if (!recentContentEl) return;
                // Create button if missing
                scrollTopBtnEl = recentContentEl.querySelector('.scroll-top-btn');
                if (!scrollTopBtnEl) {
                    scrollTopBtnEl = document.createElement('button');
                    scrollTopBtnEl.type = 'button';
                    scrollTopBtnEl.className = 'scroll-top-btn';
                    scrollTopBtnEl.setAttribute('aria-label', 'Scroll to top');
                    scrollTopBtnEl.innerHTML = '<i class="fas fa-arrow-up" aria-hidden="true"></i>';
                    recentContentEl.appendChild(scrollTopBtnEl);
                }
                // Click to scroll to top
                scrollTopBtnEl.addEventListener('click', () => {
                    try { recentContentEl.scrollTo({ top: 0, behavior: 'smooth' }); }
                    catch (_) { recentContentEl.scrollTop = 0; }
                });
                // Toggle visibility based on scroll
                const onScroll = () => {
                    const show = (recentContentEl.scrollTop || 0) > 120;
                    scrollTopBtnEl.classList.toggle('visible', show);
                };
                recentContentEl.addEventListener('scroll', onScroll);
                // Initialize state
                onScroll();
            } catch (_) { /* silent */ }
        }

        setupScrollTopButton();
        if (globalHistoryToggle) {
            globalHistoryToggle.addEventListener('click', () => {
                const willOpen = !historyDrawer.classList.contains('open');
                setHistoryOpen(willOpen);
            });
        }
        if (historyOverlay) {
            historyOverlay.addEventListener('click', () => setHistoryOpen(false));
        }
        // Close button inside drawer header
        const drawerCloseBtn = document.getElementById('drawerCloseBtn');
        if (drawerCloseBtn) {
            drawerCloseBtn.addEventListener('click', () => setHistoryOpen(false));
        }
        // Primary action buttons: Home, Profile Grid, Profile, Logout
        const drawerHomeBtn = document.getElementById('drawerHomeBtn');
        const drawerProfileGridBtn = document.getElementById('drawerProfileGridBtn');
        const drawerProfileBtn = document.getElementById('drawerProfileBtn');
        const drawerLogoutBtn = document.getElementById('drawerLogoutBtn');
        const drawerDeactivateBtn = document.getElementById('drawerDeactivateBtn');
        const drawerSettingsBtn = document.getElementById('drawerSettingsBtn');
        const drawerUserNameEl = document.getElementById('drawerUserName');
        const drawerUserEmailEl = document.getElementById('drawerUserEmail');
        const drawerUserAvatarEl = document.getElementById('drawerUserAvatar');
        const drawerAvatarFallbackEl = document.getElementById('drawerAvatarFallback');

        if (drawerHomeBtn) {
            drawerHomeBtn.addEventListener('click', () => {
                // Home closes the drawer and scrolls to top of page
                setHistoryOpen(false);
                try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch (_) { window.scrollTo(0, 0); }
            });
        }
        if (drawerProfileBtn) {
            drawerProfileBtn.addEventListener('click', () => {
                setHistoryOpen(false);
                window.location.href = '/profile';
            });
        }
        if (drawerProfileGridBtn) {
            drawerProfileGridBtn.addEventListener('click', () => {
                setHistoryOpen(false);
                window.location.href = '/profile';
            });
        }
        if (drawerLogoutBtn) {
            drawerLogoutBtn.addEventListener('click', () => {
                // Route to server logout; login.js handles Firebase sign-out on redirect
                window.location.href = '/logout';
            });
        }
        if (drawerSettingsBtn) {
            drawerSettingsBtn.addEventListener('click', () => {
                // Temporary: route to profile settings page
                setHistoryOpen(false);
                window.location.href = '/profile';
            });
        }
        if (drawerDeactivateBtn) {
            drawerDeactivateBtn.addEventListener('click', async () => {
                const sure = confirm('Deactivate your account? This will permanently delete your data and cannot be undone.');
                if (!sure) return;
                try {
                    const resp = await fetch('/account', { method: 'DELETE' });
                    const data = await resp.json().catch(() => ({}));
                    if (!resp.ok || data.error) throw new Error(data.error || 'Failed to delete account');
                    alert('Your account has been deleted. Goodbye!');
                    // Ensure Firebase client is signed out to prevent auto re-login
                    try {
                        if (window.firebase && window.firebase.auth) {
                            await window.firebase.auth().signOut();
                        }
                    } catch (_) { /* ignore */ }
                    // Clear Firebase cached credentials (localStorage/sessionStorage)
                    try {
                        const clearKeys = (store) => {
                            try {
                                const toDel = [];
                                for (let i = 0; i < store.length; i++) {
                                    const k = store.key(i);
                                    if (k && (k.startsWith('firebase:') || k.includes('firebase'))) toDel.push(k);
                                }
                                toDel.forEach(k => { try { store.removeItem(k); } catch(_){} });
                            } catch (_) {}
                        };
                        clearKeys(localStorage);
                        clearKeys(sessionStorage);
                    } catch (_) { /* ignore */ }
                    // Redirect to login with logout flag so login.js skips auto-bind
                    window.location.href = '/login?logout=1';
                } catch (e) {
                    alert(e.message || 'Account deletion failed.');
                }
            });
        }
        // Populate user header from profile API (best-effort, non-blocking)
        (async () => {
            try {
                const resp = await fetch('/api/profile', { cache: 'no-store' });
                const data = await resp.json();
                if (resp.ok && data && data.profile) {
                    const p = data.profile;
                    if (drawerUserNameEl) drawerUserNameEl.textContent = p.username || p.name || 'User';
                    if (drawerUserEmailEl) drawerUserEmailEl.textContent = p.email || '';
                    if (drawerUserAvatarEl) {
                        if (p.avatar_url) {
                            drawerUserAvatarEl.src = p.avatar_url;
                            drawerUserAvatarEl.classList.remove('hidden');
                            if (drawerAvatarFallbackEl) drawerAvatarFallbackEl.classList.add('hidden');
                            // If image fails to load, show fallback
                            drawerUserAvatarEl.onerror = () => {
                                drawerUserAvatarEl.classList.add('hidden');
                                if (drawerAvatarFallbackEl) drawerAvatarFallbackEl.classList.remove('hidden');
                            };
                        } else {
                            drawerUserAvatarEl.classList.add('hidden');
                            if (drawerAvatarFallbackEl) drawerAvatarFallbackEl.classList.remove('hidden');
                        }
                    }
                }
            } catch (_) { /* silent */ }
        })();
        // ESC to close
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') setHistoryOpen(false);
        });
        // Default: closed initially for global overlay UX
        setHistoryOpen(false);
    }

    // ===== Recent Activity =====
    function fmtTime(ts) {
        try {
            if (!ts) return '';
            const d = new Date(ts);
            if (isNaN(d.getTime())) return '';
            return d.toLocaleString();
        } catch { return ''; }
    }

    function renderRecentUploads(uploads) {
        if (!recentUploadsEl) return;
        recentUploadsEl.innerHTML = '';
        if (!uploads || uploads.length === 0) {
            if (recentEmptyEl) { recentEmptyEl.classList.remove('hidden'); }
            if (countUploadsEl) countUploadsEl.textContent = '0';
            return;
        }
        if (recentEmptyEl) { recentEmptyEl.classList.add('hidden'); }
        if (countUploadsEl) countUploadsEl.textContent = String(uploads.length);
        uploads.forEach(u => {
            const li = document.createElement('li');
            li.className = 'recent-item upload-item';
            li.tabIndex = 0;
            li.setAttribute('role', 'button');
            li.setAttribute('aria-label', `Open upload ${u.title || 'analysis'}`);
            li.innerHTML = `
                <div class="recent-item-row">
                    <div class="recent-leading">
                        <span class="recent-thumb" aria-hidden="true"><i class="fas fa-image"></i></span>
                        <div class="recent-item-main">
                        <div class="recent-title">${(u.title || 'Untitled').toString().slice(0,80)}</div>
                        <div class="recent-meta">${fmtTime(u.created_at)}</div>
                        </div>
                    </div>
                    <div class="recent-actions"><i class="fas fa-chevron-right"></i></div>
                </div>`;
            // cursor ripple tracking
            li.addEventListener('mousemove', (e) => {
                const r = li.getBoundingClientRect();
                li.style.setProperty('--mx', `${e.clientX - r.left}px`);
                li.style.setProperty('--my', `${e.clientY - r.top}px`);
            });
            li.addEventListener('click', () => { openUpload(u.id); setHistoryOpen(false); });
            li.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') openUpload(u.id); });
            recentUploadsEl.appendChild(li);
        });
    }

    function renderRecentChats(messages) {
        if (!recentChatsEl) return;
        recentChatsEl.innerHTML = '';
        if (!messages || messages.length === 0) {
            if (recentEmptyEl) { recentEmptyEl.classList.remove('hidden'); }
            if (countChatsEl) countChatsEl.textContent = '0';
            return;
        }
        if (recentEmptyEl) { recentEmptyEl.classList.add('hidden'); }
        if (countChatsEl) countChatsEl.textContent = String(messages.length);
        messages.forEach(m => {
            const li = document.createElement('li');
            li.className = 'recent-item chat-item';
            const preview = (m.message_text || m.response_text || '').toString();
            li.innerHTML = `
                <div class="recent-item-row">
                    <div class="recent-leading">
                        <span class="recent-thumb" aria-hidden="true"><i class="fas fa-comments"></i></span>
                        <div class="recent-item-main">
                        <div class="recent-title">${(preview || 'Message').slice(0,80)}</div>
                        <div class="recent-meta">${fmtTime(m.created_at)}</div>
                        </div>
                    </div>
                </div>`;
            // cursor ripple tracking
            li.addEventListener('mousemove', (e) => {
                const r = li.getBoundingClientRect();
                li.style.setProperty('--mx', `${e.clientX - r.left}px`);
                li.style.setProperty('--my', `${e.clientY - r.top}px`);
            });
            recentChatsEl.appendChild(li);
        });
    }

    // ===== Unified Search =====
    function debounce(fn, delay) {
        let t;
        return function(...args) {
            clearTimeout(t);
            t = setTimeout(() => fn.apply(this, args), delay);
        }
    }

    function renderSearchResults(items) {
        if (!searchResults) return;
        searchResults.innerHTML = '';
        if (!items || items.length === 0) {
            const li = document.createElement('li');
            li.className = 'search-empty';
            li.textContent = 'No results';
            searchResults.appendChild(li);
            return;
        }
        items.forEach(r => {
            const li = document.createElement('li');
            li.className = 'search-item';
            const icon = r.type === 'upload' ? 'fa-image' : 'fa-message';
            const title = r.type === 'upload' ? (r.title || 'Untitled upload') : 'Chat message';
            const snippet = (r.snippet || '').toString().replace(/</g,'&lt;').replace(/>/g,'&gt;');
            li.innerHTML = `
                <div class="search-row">
                    <div class="search-main">
                        <div class="search-title"><i class="fas ${icon}"></i> ${title}</div>
                        <div class="search-snippet">${snippet}</div>
                    </div>
                    <div class="search-meta">${fmtTime(r.created_at)}</div>
                </div>`;
            li.addEventListener('click', async () => {
                pendingHighlightQuery = (searchInput && searchInput.value) || '';
                if (r.type === 'message' && r.upload_id) {
                    pendingMessageScrollId = r.id;
                } else {
                    pendingMessageScrollId = null;
                }
                if (r.upload_id) {
                    await openUpload(r.upload_id);
                }
                setHistoryOpen(false);
            });
            searchResults.appendChild(li);
        });
    }

    const performSearch = debounce(async function() {
        const q = (searchInput && searchInput.value.trim()) || '';
        if (!q) {
            if (searchResults) searchResults.innerHTML = '';
            return;
        }
        try {
            const resp = await fetch(`/search?q=${encodeURIComponent(q)}`);
            const data = await resp.json();
            renderSearchResults((data && data.results) || []);
        } catch (e) {
            if (searchResults) searchResults.innerHTML = '';
        }
    }, 250);

    async function loadRecentActivity() {
        try {
            const resp = await fetch('/recent');
            if (!resp.ok) throw new Error('Failed to load recent');
            const data = await resp.json();
            recentCache = { uploads: data.uploads || [], messages: data.messages || [] };
            renderRecentUploads(recentCache.uploads);
            renderRecentChats(recentCache.messages);
        } catch (e) {
            console.warn('Recent activity load failed:', e);
            if (recentUploadsEl) recentUploadsEl.innerHTML = '';
            if (recentChatsEl) recentChatsEl.innerHTML = '';
            if (recentEmptyEl) recentEmptyEl.classList.remove('hidden');
            if (countUploadsEl) countUploadsEl.textContent = '0';
            if (countChatsEl) countChatsEl.textContent = '0';
        }
    }

    function switchRecentTab(tab) {
        if (!recentUploadsEl || !recentChatsEl) return;
        if (tab === 'uploads') {
            recentUploadsEl.classList.remove('hidden');
            recentChatsEl.classList.add('hidden');
            if (tabUploadsBtn) tabUploadsBtn.classList.add('active');
            if (tabChatsBtn) tabChatsBtn.classList.remove('active');
        } else {
            recentUploadsEl.classList.add('hidden');
            recentChatsEl.classList.remove('hidden');
            if (tabUploadsBtn) tabUploadsBtn.classList.remove('active');
            if (tabChatsBtn) tabChatsBtn.classList.add('active');
        }
        // Reset scroll position on tab switch for consistent UX
        try {
            const recentContentEl = historyDrawer && historyDrawer.querySelector('.recent-content');
            if (recentContentEl) recentContentEl.scrollTop = 0;
        } catch (_) {}
    }

    if (tabUploadsBtn) tabUploadsBtn.addEventListener('click', () => switchRecentTab('uploads'));
    if (tabChatsBtn) tabChatsBtn.addEventListener('click', () => switchRecentTab('chats'));
    if (refreshRecentBtn) refreshRecentBtn.addEventListener('click', () => loadRecentActivity());
    if (clearRecentBtn) clearRecentBtn.addEventListener('click', async () => {
        const sure = confirm('Clear your uploads and chat history from this browser? This cannot be undone.');
        if (!sure) return;
        try {
            const resp = await fetch('/history', { method: 'DELETE' });
            const data = await resp.json().catch(() => ({}));
            if (!resp.ok || data.error) throw new Error(data.error || 'Failed to clear history');
            // Reset UI
            recentCache = { uploads: [], messages: [] };
            renderRecentUploads([]);
            renderRecentChats([]);
            if (recentEmptyEl) recentEmptyEl.classList.remove('hidden');
            if (chatMessages) chatMessages.innerHTML = '';
            resultDiv.classList.add('hidden');
            alert('History cleared.');
        } catch (e) {
            alert(e.message || 'Failed to clear history');
        }
    });

    async function openUpload(id) {
        if (!id) return;
        try {
            // Show loading overlay for UX
            loadingDiv.classList.remove('hidden');
            startLoadingAnimation();
            const resp = await fetch(`/upload/${id}`);
            const data = await resp.json();
            stopLoadingAnimation();
            loadingDiv.classList.add('hidden');
            if (!resp.ok || data.error) throw new Error(data.error || 'Failed to load upload');

            // Display results using existing logic
            resultTitle.textContent = data.title || 'Historical Artifact';
            const analysis = data.analysis || {};
            // Raw text for chat context
            const rawText = analysis.full_analysis || analysis.description || analysis.context || '';
            let displayText = rawText;
            if (!displayText) {
                try { displayText = JSON.stringify(analysis, null, 2); } catch { displayText = 'No analysis available'; }
            }
            displayText = displayText
                .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
                .replace(/\*(.*?)\*/g, '<em>$1</em>')
                .replace(/\n/g, '<br>')
                .replace(/^(\d+\.\s)/gm, '<br><strong>$1</strong>');
            resultDescription.innerHTML = displayText;
            if (data.file_path) {
                const rel = (data.file_path || '').replace(/\\/g, '/');
                resultImage.src = rel.startsWith('uploads/') ? `/${rel}` : data.file_path;
            }
            resultDiv.classList.remove('hidden');
            // Ensure download section visible
            if (downloadSection) downloadSection.style.display = 'block';

            // Store simplified originalAnalysisData for chat (use RAW text) and download
            originalAnalysisData = { full_analysis: rawText, image_url: resultImage.src, title: data.title };

            // Track current upload id and load its chat history
            currentUploadId = data.id || id || null;
            if (chatMessages) chatMessages.innerHTML = '';
            await loadChatHistory(currentUploadId);
            // After loading, attempt to scroll to a pending message or highlight query
            if (pendingMessageScrollId) {
                const el = document.getElementById(`msg-${pendingMessageScrollId}`);
                if (el) {
                    el.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    el.classList.add('highlight');
                    setTimeout(() => el.classList.remove('highlight'), 2000);
                }
                pendingMessageScrollId = null;
            }
        } catch (e) {
            stopLoadingAnimation();
            loadingDiv.classList.add('hidden');
            showError(e.message || 'Failed to open upload');
        }
    }
    
    // File type selection
    fileTypeBtns.forEach(btn => {
        btn.addEventListener('click', function() {
            fileTypeBtns.forEach(b => b.classList.remove('active'));
            this.classList.add('active');
            
            const acceptType = this.getAttribute('data-accept');
            fileInput.setAttribute('accept', acceptType);
            
            const uploadText = document.querySelector('.upload-text');
            const uploadHint = document.querySelector('.upload-hint');
            const fileType = this.dataset.type;

            switch(fileType) {
                case 'image':
                    uploadText.textContent = 'Click to upload your historical image';
                    uploadHint.textContent = 'Supports JPG, PNG, GIF up to 16MB';
                    break;
                case 'pdf':
                    uploadText.textContent = 'Click to upload your historical PDF';
                    uploadHint.textContent = 'Supports PDF documents up to 16MB';
                    break;
                case 'document':
                    uploadText.textContent = 'Click to upload your historical document';
                    uploadHint.textContent = 'Supports DOC, DOCX, TXT up to 16MB';
                    break;
            }
        });
    });
    
    // File input change handler
    fileInput.addEventListener('change', function() {
        console.log("File selected:", this.files);
        
        if (this.files && this.files[0]) {
            const fileName = this.files[0].name;
            const uploadArea = document.querySelector('.upload-area');
            const uploadText = document.querySelector('.upload-text');
            const uploadHint = document.querySelector('.upload-hint');

            uploadText.innerHTML = `<i class="fas fa-check-circle"></i> ${fileName}`;
            uploadHint.textContent = 'Click "Analyze Artifact" to begin analysis';
            uploadArea.style.borderColor = 'rgba(16, 185, 129, 0.6)';
            uploadArea.style.background = 'rgba(16, 185, 129, 0.1)';

            uploadBtn.style.display = 'flex';
            uploadBtn.disabled = false;
        }
    });
    
    // Upload button handler
    // Function to enable text analysis for an upload
    function enableTextAnalysis(uploadId) {
        const analyzeBtn = document.getElementById('analyze-text-btn');
        if (analyzeBtn) {
            analyzeBtn.dataset.uploadId = uploadId;
            // Show the text analysis panel
            if (window.textAnalysisUI) {
                window.textAnalysisUI.show();
            }
        }
    }

    uploadBtn.addEventListener('click', function() {
        console.log("Upload button clicked");
        const file = fileInput.files[0];
        
        if (!file) {
            showError('Please select a file first.');
            return;
        }

        // Show loading
        loadingDiv.classList.remove('hidden');
        resultDiv.classList.add('hidden');
        errorDiv.classList.add('hidden');
        
        // Show loading animation
        startLoadingAnimation();
        
        // Prepare form data with language
        const formData = new FormData();
        formData.append('file', file);
        
        // Get selected language
        const selectedLanguage = preUploadLanguageSelect ? preUploadLanguageSelect.value : 'en';
        formData.append('language', selectedLanguage);
        // Force re-analysis so language change always regenerates full content
        formData.append('force', '1');
        currentContentLanguage = selectedLanguage;

        // Disable button during analysis
        const originalBtnHtml = uploadBtn.innerHTML;
        uploadBtn.disabled = true;
        uploadBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Analyzing...';

        // Send to server
        fetch('/upload', {
            method: 'POST',
            body: formData
        })
        .then(response => {
            if (!response.ok) {
                return response.json().then(err => {
                    throw new Error(err.error || 'Failed to analyze file');
                });
            }
            return response.json();
        })
        .then(data => {
            stopLoadingAnimation();
            loadingDiv.classList.add('hidden');

            if (data.error) {
                showError(data.error);
                return;
            }
            
            // Display results
            resultTitle.textContent = data.name || 'Historical Artifact';
            
            // Store the analysis data
            originalAnalysisData = data;
            
            // Get display text
            let displayText = data.full_analysis || data.description || data.context || 'No analysis available';
            
            // Convert markdown-style formatting to HTML
            displayText = displayText
                .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>')
                .replace(/\*(.*?)\*/g, '<em>$1</em>')
                .replace(/\n/g, '<br>')
                .replace(/^(\d+\.\s)/gm, '<br><strong>$1</strong>');

            resultDescription.innerHTML = displayText;

            // Set image
            if (data.image_url) {
                resultImage.src = data.image_url;
            } else {
                resultImage.src = URL.createObjectURL(file);
            }

            resultDiv.classList.remove('hidden');

            // Show download section now that we have data
            if (downloadSection) {
                downloadSection.style.display = 'block';
            }

            // Track new upload id and load its chat history
            currentUploadId = data.upload_id || null;
            if (chatMessages) chatMessages.innerHTML = '';
            if (currentUploadId) {
                loadChatHistory(currentUploadId);
                
                // Enable text analysis for this upload
                enableTextAnalysis(currentUploadId);
                
                // If we have text analysis data, update the UI
                if (data.text_analysis) {
                    try {
                        const analysis = typeof data.text_analysis === 'string' ? 
                            JSON.parse(data.text_analysis) : data.text_analysis;
                            
                        if (window.textAnalysisUI) {
                            window.textAnalysisUI.updateResults({
                                extracted_text: data.extracted_text || '',
                                analysis: analysis
                            });
                            window.textAnalysisUI.show();
                        }
                    } catch (e) {
                        console.error('Error parsing text analysis:', e);
                    }
                }
            }
        })
        .catch(error => {
            loadingDiv.classList.add('hidden');
            showError(error.message);
        })
        .finally(() => {
            uploadBtn.disabled = false;
            uploadBtn.innerHTML = originalBtnHtml;
        });
    });
    
    // Error display
    function showError(message) {
        errorDiv.querySelector('.error-message').textContent = message;
        errorDiv.classList.remove('hidden');
    }
    
    // Loading animation functions
    let loadingSteps = ['step1', 'step2', 'step3', 'step4'];
    let currentStep = 0;
    let loadingInterval;
    let progressInterval;

    function startLoadingAnimation() {
        currentStep = 0;
        let progress = 0;
        
        // Reset all steps
        loadingSteps.forEach(stepId => {
            const step = document.getElementById(stepId);
            if (step) {
                step.classList.remove('active');
                step.removeAttribute('aria-current');
            }
        });
        
        // Start first step
        const firstStep = document.getElementById('step1');
        if (firstStep) {
            firstStep.classList.add('active');
            firstStep.setAttribute('aria-current', 'step');
        }
        
        // Update loading text
        const loadingTexts = [
            'Processing your file...',
            'Analyzing historical content...',
            'Researching historical context...',
            'Generating detailed analysis...'
        ];
        
        const loadingSubtitle = document.getElementById('loadingSubtitle');
        const progressFill = document.getElementById('progressFill');
        const progressText = document.getElementById('progressText');

        function updateStepsForProgress(pct) {
            // Map: 0-25 step1, 26-50 step2, 51-75 step3, 76-100 step4
            let stepIndex = 0;
            if (pct >= 76) stepIndex = 3; else if (pct >= 51) stepIndex = 2; else if (pct >= 26) stepIndex = 1; else stepIndex = 0;

            loadingSteps.forEach((id, idx) => {
                const el = document.getElementById(id);
                if (!el) return;
                el.classList.remove('active', 'blink', 'completed');
                el.removeAttribute('aria-current');
                if (idx < stepIndex) {
                    // Completed (green)
                    el.classList.add('completed');
                } else if (idx === stepIndex) {
                    // Current stage blinking (yellow)
                    el.classList.add('blink');
                    el.classList.add('active');
                    el.setAttribute('aria-current', 'step');
                } else {
                    // future steps remain default
                }
            });

            if (pct >= 100) {
                // Mark all as completed
                loadingSteps.forEach(id => {
                    const el = document.getElementById(id);
                    if (el) { el.classList.remove('blink', 'active'); el.classList.add('completed'); }
                });
            }

            if (loadingSubtitle) {
                if (stepIndex === 0) loadingSubtitle.textContent = 'Processing image...';
                else if (stepIndex === 1) loadingSubtitle.textContent = 'Running AI analysis...';
                else if (stepIndex === 2) loadingSubtitle.textContent = 'Doing historical research...';
                else loadingSubtitle.textContent = 'Generating report...';
            }
        }
    
    // Step progression derives from progress directly; keep a light timer to ensure UI stays synced
    loadingInterval = setInterval(() => {
        updateStepsForProgress(progress);
    }, 400);

    // Progress bar animation
    progressInterval = setInterval(() => {
        progress += Math.random() * 15;
        if (progress > 90) progress = 90;
        if (progressFill) progressFill.style.width = progress + '%';
        if (progressText) progressText.textContent = Math.round(progress) + '%';
        updateStepsForProgress(progress);
    }, 500);
}

function stopLoadingAnimation() {
    if (loadingInterval) {
        clearInterval(loadingInterval);
        loadingInterval = null;
    }
    if (progressInterval) {
        clearInterval(progressInterval);
        progressInterval = null;
    }
    
    // Complete progress bar
    const progressFill = document.getElementById('progressFill');
    const progressText = document.getElementById('progressText');
    if (progressFill) progressFill.style.width = '100%';
    if (progressText) progressText.textContent = '100%';
    
    // Mark all steps completed
    ['step1','step2','step3','step4'].forEach(id => {
        const s = document.getElementById(id);
        if (s) { s.classList.remove('blink', 'active'); s.classList.add('completed'); }
    });
    
    const loadingSubtitle = document.getElementById('loadingSubtitle');
    if (loadingSubtitle) {
        loadingSubtitle.textContent = 'Analysis complete!';
    }
}

// Chat send routine reused by submit and button click
async function sendChatMessage() {
    const msg = chatInput.value.trim();
    if (!msg) return;

    appendChatBubble(msg, 'user');
    chatInput.value = '';

    const payload = {
        message: msg,
        context: originalAnalysisData && (originalAnalysisData.full_analysis || '') || '',
        user_language: currentContentLanguage || 'en',
        upload_id: currentUploadId || undefined
    };

    try {
        if (chatLoading) chatLoading.classList.remove('hidden');
        const resp = await fetch('/chat', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await resp.json();
        const reply = data && data.response ? data.response : '...';
        appendChatBubble(reply, 'bot');
    } catch (err) {
        appendChatBubble('Error contacting chat service.', 'bot');
    } finally {
        if (chatLoading) chatLoading.classList.add('hidden');
    }
}

// Chat submit handler: prevent refresh
if (chatForm && chatInput && chatMessages) {
    chatForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        await sendChatMessage();
    });
}

// Send button click handler
if (sendBtn) {
    sendBtn.addEventListener('click', async () => {
        await sendChatMessage();
    });
}

function appendChatBubble(text, role) {
    if (!chatMessages) return;
    const div = document.createElement('div');
    div.className = `chat-bubble ${role}`;
    // Basic formatting: convert newlines to breaks
    div.innerHTML = (text || '').replace(/\n/g, '<br>');
    chatMessages.appendChild(div);
    // Auto-scroll to bottom
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Red note bubble for off-topic notices
function appendNoteBubble(text) {
    if (!chatMessages) return;
    const div = document.createElement('div');
    div.className = 'chat-note offtopic';
    div.innerHTML = `<i class="fas fa-info-circle" aria-hidden="true"></i> ${
        (text || '').replace(/\n/g, '<br>')
    }`;
    chatMessages.appendChild(div);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Load and render chat history for a specific upload
async function loadChatHistory(uploadId) {
    if (!uploadId || !chatMessages) return;
    try {
        const resp = await fetch(`/chat/history?upload_id=${encodeURIComponent(uploadId)}`);
        const data = await resp.json();
        const msgs = (data && data.messages) ? data.messages : [];
        // Ensure empty before rendering
        chatMessages.innerHTML = '';
        const q = (pendingHighlightQuery || '').toLowerCase();
        msgs.forEach(m => {
            const textRaw = m.role === 'user' ? (m.message_text || '') : (m.response_text || '');
            let html = (textRaw || '').replace(/\n/g, '<br>');
            if (q && textRaw.toLowerCase().includes(q)) {
                const re = new RegExp(`(${q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'ig');
                html = html.replace(re, '<mark>$1</mark>');
            }
            const div = document.createElement('div');
            div.className = `chat-bubble ${m.role === 'user' ? 'user' : 'bot'}`;
            div.id = `msg-${m.id}`;
            div.innerHTML = html;
            chatMessages.appendChild(div);
        });
        // Clear highlight query after render
        pendingHighlightQuery = '';
    } catch (e) {
        // Non-fatal: history load failure shouldn't block UI
        console.warn('Failed to load chat history', e);
    }
}

// Download PDF with image
async function fetchAsBase64(url) {
    const res = await fetch(url);
    const blob = await res.blob();
    return new Promise((resolve) => {
        const reader = new FileReader();
        reader.onloadend = () => resolve(reader.result.split(',')[1]);
        reader.readAsDataURL(blob);
    });
}

if (downloadBtn) {
    downloadBtn.addEventListener('click', async () => {
        const original = downloadBtn.innerHTML;
        downloadBtn.disabled = true;
        downloadBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Generating...';
        try {
            const title = (resultTitle && resultTitle.textContent) || 'Historical Artifact';
            const language = (typeof currentContentLanguage !== 'undefined' && currentContentLanguage) ? currentContentLanguage : 'en';
            const content = (originalAnalysisData && originalAnalysisData.full_analysis) || (resultDescription ? resultDescription.innerText : '');

            let image_data = null;
            if (resultImage && resultImage.src) {
                try { image_data = await fetchAsBase64(resultImage.src); } catch (_) { image_data = null; }
            }

            const payload = { title, content, language, image_data };
            const resp = await fetch('/download', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            if (!resp.ok) throw new Error('Failed to generate PDF');
            const blob = await resp.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `${title.replace(/[^\w\- ]+/g, '').slice(0,80) || 'analysis'}.pdf`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
        } catch (e) {
            console.error('Download failed', e);
            alert('Failed to generate PDF.');
        } finally {
            downloadBtn.disabled = false;
            downloadBtn.innerHTML = original;
        }
    });
}

// Initialize
uploadBtn.disabled = true;
// Load recent on startup only if recent elements exist (supports layout without history drawer)
if (recentUploadsEl || recentChatsEl) {
    loadRecentActivity();
    switchRecentTab('uploads');
}
// Wire search input (only if present)
if (searchInput) {
    searchInput.addEventListener('input', performSearch);
}
// Load user profile avatar into UI
loadProfileAvatar();
});
