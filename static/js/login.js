// Firebase configuration - Replace with your actual Firebase config
const firebaseConfig = {
  apiKey: "AIzaSyDL4aTyCFkAWX3zrS4Cy0fXg8A9UMXGxv0",
  authDomain: "historical-image-analyze-d1b0b.firebaseapp.com",
  projectId: "historical-image-analyze-d1b0b",
  storageBucket: "historical-image-analyze-d1b0b.firebasestorage.app",
  messagingSenderId: "41998246499",
  appId: "1:41998246499:web:bd8d27ba4fdc479a3e4e56"
};

// Initialize Firebase
firebase.initializeApp(firebaseConfig);
const auth = firebase.auth();

// Utility: clear Firebase cached credentials from storage
function clearFirebaseStorage() {
  try {
    // Clear localStorage keys used by Firebase
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key) continue;
      if (key.startsWith('firebase:') || key.includes('firebase')) {
        try { localStorage.removeItem(key); } catch (_) {}
      }
    }
  } catch (_) {}
  try {
    // Clear sessionStorage keys used by Firebase
    for (let i = 0; i < sessionStorage.length; i++) {
      const key = sessionStorage.key(i);
      if (!key) continue;
      if (key.startsWith('firebase:') || key.includes('firebase')) {
        try { sessionStorage.removeItem(key); } catch (_) {}
      }
    }
  } catch (_) {}
}

// Detect logout flow ASAP and sign out before registering auth listeners
const __url = new URL(window.location.href);
const __logoutFlow = __url.searchParams.get('logout') === '1';
if (__logoutFlow) {
  // Prevent auto-binding this cycle
  try {
    // Disable persistence so no session is restored
    if (firebase && firebase.auth && firebase.auth.Auth && firebase.auth.Auth.Persistence) {
      auth.setPersistence(firebase.auth.Auth.Persistence.NONE).catch(() => {});
    }
  } catch (_) {}
  try { auth.signOut(); } catch (_) {}
  clearFirebaseStorage();
}

// DOM elements
const signUpButton = document.getElementById('signUp');
const signInButton = document.getElementById('signIn');
const container = document.getElementById('container');
const signUpForm = document.getElementById('signUpForm');
const signInForm = document.getElementById('signInForm');
const forgotPasswordModal = document.getElementById('forgotPasswordModal');
const forgotPasswordLink = document.getElementById('forgotPassword');
const sendResetEmailBtn = document.getElementById('sendResetEmail');
const resetEmailInput = document.getElementById('resetEmail');
// Helpers (added buttons)
const resendLinkBtn = document.getElementById('resendLinkBtn');
const useFallbackBtn = document.getElementById('useFallbackBtn');

// Social login buttons
const facebookSignUp = document.getElementById('facebookSignUp');
const googleSignUp = document.getElementById('googleSignUp');
const linkedinSignUp = document.getElementById('linkedinSignUp');
const facebookSignIn = document.getElementById('facebookSignIn');
const googleSignIn = document.getElementById('googleSignIn');
const linkedinSignIn = document.getElementById('linkedinSignIn');

// Form switching
signUpButton.addEventListener('click', () => {
    container.classList.add("right-panel-active");
});

signInButton.addEventListener('click', () => {
    container.classList.remove("right-panel-active");
});

// Toast notification function
function showToast(message, isError = false) {
    // Remove existing toasts
    document.querySelectorAll('.toast').forEach(toast => {
        toast.remove();
    });
    
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    
    if (isError) {
        toast.style.backgroundColor = '#ff4b2b';
    } else {
        toast.style.backgroundColor = '#4CAF50';
    }
    
    document.body.appendChild(toast);
    
    setTimeout(() => {
        toast.classList.add('show');
    }, 100);
    
    setTimeout(() => {
        toast.classList.remove('show');
        setTimeout(() => {
            if (toast.parentNode) {
                document.body.removeChild(toast);
            }
        }, 500);
    }, 3000);
}

// Send Firebase ID token to backend and bind session
async function backendLogin(user, displayName = '') {
  try {
    const idToken = await user.getIdToken();
    const resp = await fetch('/auth/firebase_login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ idToken, displayName })
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({ error: resp.statusText }));
      throw new Error(err.error || 'Login failed');
    }
    return await resp.json();
  } catch (e) {
    console.error('Backend login error:', e);
    showToast(e.message || 'Server login failed', true);
    throw e;
  }
}

// Save username to backend
async function saveUsername(name) {
  if (!name) return;
  try {
    await fetch('/auth/set_username', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: name })
    });
  } catch (e) {
    console.warn('Failed to save username:', e);
  }
}

// Show loading state on button
function setButtonLoading(button, isLoading) {
    if (isLoading) {
        button.dataset.originalText = button.innerHTML;
        button.innerHTML = '<div class="spinner"></div>';
        button.disabled = true;
    } else {
        button.innerHTML = button.dataset.originalText;
        button.disabled = false;
    }
}

// Modal functions
function openModal(modal) {
    modal.style.display = 'block';
}

function closeModal(modal) {
    modal.style.display = 'none';
}

// Close modals when clicking on X
document.querySelectorAll('.close').forEach(closeBtn => {
    closeBtn.addEventListener('click', () => {
        closeModal(closeBtn.closest('.modal'));
    });
});

// Close modals when clicking outside
window.addEventListener('click', (e) => {
    if (e.target.classList.contains('modal')) {
        closeModal(e.target);
    }
});

// ----- Simple signup flow (create -> send email verification -> redirect to Sign In) -----
const signupEmailInput = document.getElementById('signupEmail');
const signupUsernameInput = document.getElementById('signupUsername');
const signupPasswordInput = document.getElementById('signupPassword');

// Sign up form submission (simple)
signUpForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const submitBtn = signUpForm.querySelector('button');
  const email = signupEmailInput.value.trim();
  const username = signupUsernameInput.value.trim();
  const password = signupPasswordInput.value;
  if (!email || !username || !password) {
    showToast('Please fill all fields.', true);
    return;
  }
  if (password.length < 6) {
    showToast('Password should be at least 6 characters.', true);
    return;
  }
  setButtonLoading(submitBtn, true);
  try {
    const cred = await auth.createUserWithEmailAndPassword(email, password);
    const user = cred.user;
    try { await user.updateProfile({ displayName: username }); } catch (_) {}
    try { await user.sendEmailVerification(); } catch (e) { console.warn('sendEmailVerification failed:', e); }
    showToast('Verification link sent. Check your inbox or Spam. Verify, then sign in.');
    // Sign out to force verification before login
    try { await auth.signOut(); } catch (_) {}
    // Switch to Sign In panel
    container.classList.remove('right-panel-active');
  } catch (error) {
    console.error('Signup error:', error);
    if (error.code === 'auth/email-already-in-use') {
      showToast('Email already registered. Please sign in.', true);
      container.classList.remove('right-panel-active');
    } else if (error.code === 'auth/invalid-email') {
      showToast('Invalid email address.', true);
    } else if (error.code === 'auth/weak-password') {
      showToast('Weak password. Use at least 6 characters.', true);
    } else {
      showToast(error.message || 'Failed to sign up.', true);
    }
  } finally {
    setButtonLoading(submitBtn, false);
  }
});

// Sign in form submission
signInForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const email = document.getElementById('loginEmail').value;
    const password = document.getElementById('loginPassword').value;
    const submitBtn = signInForm.querySelector('button');
    
    setButtonLoading(submitBtn, true);
    
    try {
        const userCredential = await auth.signInWithEmailAndPassword(email, password);
        const user = userCredential.user;
        if (!user.emailVerified) {
            showToast('Please verify your email first, then sign in.', true);
            try { await auth.signOut(); } catch (_) {}
            return;
        }
        await backendLogin(user, user.displayName || '');
        showToast('Login successful! Redirecting...');
        setTimeout(() => { window.location.href = '/'; }, 600);
        
    } catch (error) {
        console.error('Sign in error:', error);
        
        if (error.code === 'auth/user-not-found') {
            showToast('No account found with this email.', true);
        } else if (error.code === 'auth/wrong-password') {
            showToast('Incorrect password.', true);
        } else {
            showToast(error.message, true);
        }
    } finally {
        setButtonLoading(submitBtn, false);
    }
});

// Forgot password functionality
forgotPasswordLink.addEventListener('click', (e) => {
    e.preventDefault();
    openModal(forgotPasswordModal);
});

sendResetEmailBtn.addEventListener('click', async () => {
    const email = resetEmailInput.value.trim();
    
    if (!email) {
        showToast('Please enter your email address.', true);
        return;
    }
    
    // Validate email format
    const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (!emailRegex.test(email)) {
        showToast('Please enter a valid email address.', true);
        return;
    }
    
    setButtonLoading(sendResetEmailBtn, true);
    
    try {
        // Use Firebase password reset directly (like email verification)
        await auth.sendPasswordResetEmail(email);
        showToast('Password reset email sent! Check your inbox and spam folder.');
        closeModal(forgotPasswordModal);
        resetEmailInput.value = '';
        
    } catch (error) {
        console.error('Firebase password reset error:', error);
        
        if (error.code === 'auth/user-not-found') {
            showToast('No account found with this email address.', true);
        } else if (error.code === 'auth/invalid-email') {
            showToast('Invalid email address.', true);
        } else if (error.code === 'auth/too-many-requests') {
            showToast('Too many reset attempts. Please wait before trying again.', true);
        } else {
            showToast('Failed to send reset instructions. Please try again.', true);
        }
    } finally {
        setButtonLoading(sendResetEmailBtn, false);
    }
});

// Google Sign In
function setupGoogleSignIn() {
    const provider = new firebase.auth.GoogleAuthProvider();
    
    // Add event listeners to both Google buttons (with null checks)
    [googleSignUp, googleSignIn].forEach(button => {
        if (button) {
            button.addEventListener('click', (e) => {
                e.preventDefault();
                socialSignIn(provider, 'Google');
            });
        }
    });
}

// Facebook Sign In
function setupFacebookSignIn() {
    const provider = new firebase.auth.FacebookAuthProvider();
    
    // Add event listeners to both Facebook buttons (with null checks)
    [facebookSignUp, facebookSignIn].forEach(button => {
        if (button) {
            button.addEventListener('click', (e) => {
                e.preventDefault();
                socialSignIn(provider, 'Facebook');
            });
        }
    });
}

// LinkedIn Sign In (Note: LinkedIn requires special setup)
function setupLinkedInSignIn() {
    // LinkedIn integration is more complex and requires OAuth 2.0 setup
    // This is a placeholder implementation
    
    [linkedinSignUp, linkedinSignIn].forEach(button => {
        if (button) {
            button.addEventListener('click', (e) => {
                e.preventDefault();
                showToast('LinkedIn login is not configured yet. Please use another method.', true);
            });
        }
    });
}

// Generic social sign in function
function socialSignIn(provider, providerName) {
    setButtonLoading(document.activeElement, true);
    
    auth.signInWithPopup(provider)
    .then((result) => {
        // This gives you a Google Access Token for accessing Google API
        const credential = result.credential;
        const token = credential.accessToken;
        
        // The signed-in user info
        const user = result.user;
        
        backendLogin(user, user.displayName || '')
        .then(() => {
            showToast(`Signed in with ${providerName}! Redirecting...`);
            setTimeout(() => { window.location.href = '/'; }, 600);
        });
    })
    .catch((error) => {
        console.error(`Social sign in error (${providerName}):`, error);
        
        // Handle Errors here
        const errorCode = error.code;
        const errorMessage = error.message;
        
        if (errorCode === 'auth/account-exists-with-different-credential') {
            showToast('An account already exists with the same email address but different sign-in credentials. Please try signing in with a different method.', true);
        } else {
            showToast(errorMessage, true);
        }
    })
    .finally(() => {
        setButtonLoading(document.activeElement, false);
    });
}

// Check if user is already logged in
auth.onAuthStateChanged((user) => {
    const url = new URL(window.location.href);
    const isLogoutFlow = url.searchParams.get('logout') === '1';
    if (isLogoutFlow) {
        // During logout flow, do not auto bind or redirect
        return;
    }
    if (user) {
        if (!user.emailVerified) {
            // Do not auto-login unverified users
            return;
        }
        backendLogin(user, user.displayName || '').then(() => {
            if (location.pathname === '/login') {
                window.location.href = '/';
            }
        }).catch(() => {});
    }
});

// Initialize when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    initSlideshow();
    
    // Add animation delay to form elements for sequential appearance
    const formElements = document.querySelectorAll('form > *');
    formElements.forEach((el, index) => {
        el.style.animationDelay = `${index * 0.1}s`;
    });
    
    // Setup social login providers
    setupGoogleSignIn();
    setupFacebookSignIn();
    setupLinkedInSignIn();

    // If redirected from /logout, sign out Firebase client too (redundant safety)
    const url = new URL(window.location.href);
    const isLogoutFlow = url.searchParams.get('logout') === '1';
    if (isLogoutFlow) {
        auth.signOut().finally(() => {
            clearFirebaseStorage();
            // Clean the URL without reload and show confirmation
            url.searchParams.delete('logout');
            window.history.replaceState({}, document.title, url.pathname + url.search);
            showToast('Signed out. Please sign in.');
        });
    }

    // Hook up helpers
    if (resendLinkBtn) {
      resendLinkBtn.addEventListener('click', (e) => {
        e.preventDefault();
        handleResendVerification();
      });
    }
    if (useFallbackBtn) {
      useFallbackBtn.addEventListener('click', (e) => {
        e.preventDefault();
        handleUseFallback();
      });
    }
});

// Slide switching
let currentSlide = 0;
const slides = document.querySelectorAll('.slide');
const slideCount = slides.length;

// Initialize slideshow
function initSlideshow() {
    if (slides.length > 0) {
        setInterval(() => {
            slides[currentSlide].classList.remove('active');
            currentSlide = (currentSlide + 1) % slideCount;
            slides[currentSlide].classList.add('active');
        }, 5000);
    }
}