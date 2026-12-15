/* Condition variables and GetThreadId for Windows 2000 and XP.
 *
 * libstdc++'s guard.o (GCC 13, win32 thread model: the locks around the
 * function-local statics of std::locale, which std::ifstream pulls in)
 * calls libgcc's gthr-win32-cond.o and gthr-win32.o, which import
 * InitializeConditionVariable, SleepConditionVariableCS,
 * WakeConditionVariable, WakeAllConditionVariable and GetThreadId from
 * kernel32.dll. Those exist only from Windows Vista, so without this file
 * the .exe does not start on 2000 or XP ("entry point not found").
 * Defining the import pointers here makes the linker take these instead
 * of the kernel32 imports.
 *
 * EccEdc has one thread, so the waits below never happen; they are still
 * a correct condition variable. The CONDITION_VARIABLE is one pointer,
 * zero when initialized: here it points to a list of waiters (made on
 * first use), each with its own event. A waiter joins the list before it
 * leaves the critical section, so a wake cannot be lost.
 *
 * GetThreadId is the one of DiscImageCreator's w2k branch (w2k/getthreadid.c):
 * NtQueryInformationThread, which Windows 2000 has, looked up at run time.
 */
#include <windows.h>

typedef struct waiter {
	HANDLE event;
	struct waiter *next;
	int woken;
} waiter;

typedef struct {
	CRITICAL_SECTION lock;
	waiter *head;
} w2k_cond;

static w2k_cond *cond_get(PVOID *cv)
{
	w2k_cond *c = (w2k_cond *)*cv;
	if (c) {
		return c;
	}
	c = (w2k_cond *)HeapAlloc(GetProcessHeap(), HEAP_ZERO_MEMORY, sizeof(*c));
	if (!c) {
		return NULL;
	}
	InitializeCriticalSection(&c->lock);
	if (InterlockedCompareExchangePointer(cv, c, NULL) != NULL) {
		/* another thread made it first */
		DeleteCriticalSection(&c->lock);
		HeapFree(GetProcessHeap(), 0, c);
	}
	return (w2k_cond *)*cv;
}

static VOID WINAPI w2k_InitializeConditionVariable(PVOID *cv)
{
	*cv = NULL;
}

/* Wakes the first waiter in the list; the caller holds c->lock */
static void wake_one(w2k_cond *c)
{
	waiter *w = c->head;
	if (w) {
		c->head = w->next;
		w->woken = 1;
		SetEvent(w->event);
	}
}

static VOID WINAPI w2k_WakeConditionVariable(PVOID *cv)
{
	w2k_cond *c = cond_get(cv);
	if (c) {
		EnterCriticalSection(&c->lock);
		wake_one(c);
		LeaveCriticalSection(&c->lock);
	}
}

static VOID WINAPI w2k_WakeAllConditionVariable(PVOID *cv)
{
	w2k_cond *c = cond_get(cv);
	if (c) {
		EnterCriticalSection(&c->lock);
		while (c->head) {
			wake_one(c);
		}
		LeaveCriticalSection(&c->lock);
	}
}

static BOOL WINAPI w2k_SleepConditionVariableCS(PVOID *cv, CRITICAL_SECTION *cs, DWORD ms)
{
	w2k_cond *c = cond_get(cv);
	waiter me, **p;
	DWORD r, err;
	if (!c || !(me.event = CreateEventA(NULL, TRUE, FALSE, NULL))) {
		SetLastError(ERROR_NOT_ENOUGH_MEMORY);
		return FALSE;
	}
	me.woken = 0;
	EnterCriticalSection(&c->lock);
	/* at the end of the list: waiters are woken in order */
	for (p = &c->head; *p; p = &(*p)->next) {
	}
	me.next = NULL;
	*p = &me;
	LeaveCriticalSection(&c->lock);

	LeaveCriticalSection(cs);
	r = WaitForSingleObject(me.event, ms);
	err = r == WAIT_TIMEOUT ? ERROR_TIMEOUT : GetLastError();
	EnterCriticalSection(&c->lock);
	if (!me.woken) {
		/* timed out (or failed) before a wake: leave the list */
		for (p = &c->head; *p; p = &(*p)->next) {
			if (*p == &me) {
				*p = me.next;
				break;
			}
		}
	}
	LeaveCriticalSection(&c->lock);
	CloseHandle(me.event);
	EnterCriticalSection(cs);
	if (!me.woken) {
		SetLastError(err);
		return FALSE;
	}
	return TRUE;
}

typedef struct {
	LONG ExitStatus;
	PVOID TebBaseAddress;
	HANDLE UniqueProcess;
	HANDLE UniqueThread;
	ULONG_PTR AffinityMask;
	LONG Priority;
	LONG BasePriority;
} W2K_THREAD_BASIC_INFORMATION;

typedef LONG (WINAPI *NtQueryInformationThread_t)(HANDLE, int, PVOID, ULONG, PULONG);

static DWORD WINAPI w2k_GetThreadId(HANDLE thread)
{
	static NtQueryInformationThread_t query;
	W2K_THREAD_BASIC_INFORMATION info;
	if (thread == GetCurrentThread()) {
		return GetCurrentThreadId();
	}
	if (!query) {
		HMODULE ntdll = GetModuleHandleA("ntdll.dll");
		query = ntdll ? (NtQueryInformationThread_t)(void (*)(void))
			GetProcAddress(ntdll, "NtQueryInformationThread") : NULL;
		if (!query) {
			SetLastError(ERROR_PROC_NOT_FOUND);
			return 0;
		}
	}
	/* 0 = ThreadBasicInformation */
	if (query(thread, 0, &info, sizeof(info), NULL) < 0) {
		SetLastError(ERROR_INVALID_HANDLE);
		return 0;
	}
	return (DWORD)(ULONG_PTR)info.UniqueThread;
}

/* the import pointers libgcc calls through (__imp__Name@N) */
VOID (WINAPI *w2k_imp_InitializeConditionVariable)(PVOID *)
	__asm__("__imp__InitializeConditionVariable@4") = w2k_InitializeConditionVariable;
VOID (WINAPI *w2k_imp_WakeConditionVariable)(PVOID *)
	__asm__("__imp__WakeConditionVariable@4") = w2k_WakeConditionVariable;
VOID (WINAPI *w2k_imp_WakeAllConditionVariable)(PVOID *)
	__asm__("__imp__WakeAllConditionVariable@4") = w2k_WakeAllConditionVariable;
BOOL (WINAPI *w2k_imp_SleepConditionVariableCS)(PVOID *, CRITICAL_SECTION *, DWORD)
	__asm__("__imp__SleepConditionVariableCS@12") = w2k_SleepConditionVariableCS;
DWORD (WINAPI *w2k_imp_GetThreadId)(HANDLE)
	__asm__("__imp__GetThreadId@4") = w2k_GetThreadId;
