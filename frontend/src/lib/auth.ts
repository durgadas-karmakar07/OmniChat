/** Who is signed in. Firebase keeps the accounts and checks the passwords. */

import { FirebaseError, initializeApp } from "firebase/app";
import {
  createUserWithEmailAndPassword,
  getAuth,
  GoogleAuthProvider,
  onAuthStateChanged,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  type User,
} from "firebase/auth";

import { createStore } from "@/lib/store";

// These values only tell Google which Firebase project this is. They are not secret, as every
// visitor's browser needs them. The Firebase console decides which websites may use them.
const app = initializeApp({
  apiKey: "AIzaSyDZxUVUqy28k7LD0YLLwQql0GvPSdyOgsI",
  authDomain: "omnichat-a7e72.firebaseapp.com",
  projectId: "omnichat-a7e72",
  appId: "1:445809544523:web:fa998d110c1d08c123ecce",
});

/** The id of the user whose keys are in this browser tab. */
const OWNER_NAME = "omnichat.user";

const store = createStore<{ user: User | null | undefined }>(() => {
  onAuthStateChanged(getAuth(app), (user) => {
    const owner = sessionStorage.getItem(OWNER_NAME);
    if (owner && owner !== user?.uid) {
      // They signed out, here or in another tab. The next person must not find their keys
      // and chats, so forget everything and start again, without "#usage" in the address.
      sessionStorage.clear();
      window.location.replace(window.location.pathname);
      return;
    }
    if (user) sessionStorage.setItem(OWNER_NAME, user.uid);
    store.set({ user });
  });
  return { user: undefined };
});

/** The user, or null if nobody is signed in. It is undefined until Firebase has found out. */
export function useUser(): User | null | undefined {
  return store.useValue()?.user;
}

/** The proof of who the user is, which the backend asks for. Firebase renews it every hour. */
export async function getToken(): Promise<string | undefined> {
  return getAuth(app).currentUser?.getIdToken();
}

export async function signInWithGoogle() {
  await signInWithPopup(getAuth(app), new GoogleAuthProvider());
}

export async function signInWithPassword(email: string, password: string) {
  await signInWithEmailAndPassword(getAuth(app), email, password);
}

export async function createAccount(email: string, password: string) {
  await createUserWithEmailAndPassword(getAuth(app), email, password);
}

/** Send an email with a link to choose a new password. */
export async function sendResetLink(email: string) {
  await sendPasswordResetEmail(getAuth(app), email);
}

export async function signOut() {
  await getAuth(app).signOut();
}

/** Say in plain words what went wrong, or nothing if the user just closed Google's window. */
export function explainSignInProblem(error: unknown): string | undefined {
  switch (error instanceof FirebaseError ? error.code : undefined) {
    case "auth/popup-closed-by-user":
    case "auth/cancelled-popup-request":
    case "auth/user-cancelled":
      return undefined;
    case "auth/popup-blocked":
      return "Your browser blocked Google's window. Allow pop-ups for this website, then try again.";
    case "auth/invalid-credential":
      return "This email and password don't belong together. Check both, or create an account if you are new here.";
    case "auth/email-already-in-use":
      return "There is already an account with this email. Sign in instead.";
    case "auth/weak-password":
      return "Choose a password with at least 6 characters.";
    case "auth/invalid-email":
      return "This doesn't look like a full email address. Check it and try again.";
    case "auth/user-disabled":
      return "This account has been blocked.";
    case "auth/too-many-requests":
      return "Too many attempts. Wait a few minutes, then try again.";
    case "auth/network-request-failed":
      return "Google can't be reached to check your sign-in. Check your internet connection, then try again.";
    case "auth/operation-not-allowed":
      return "This way of signing in isn't set up yet. If this is your OmniChat, turn it on in the Firebase console.";
    case "auth/unauthorized-domain":
      return "Google sign-in isn't set up for this web address yet. If this is your OmniChat, add the address to the authorized domains in the Firebase console.";
    default:
      return "Signing in didn't work. Try again in a moment.";
  }
}
