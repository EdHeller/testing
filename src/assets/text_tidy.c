/*
 * text_tidy.c - small corrections to the English text read from the
 * player's own install (stage titles and goals, part descriptions,
 * cutscene captions and dialogue), applied as the text is loaded.
 *
 * Only the corrected phrases are kept here, not the game's text. A space
 * in a pattern matches any run of spaces and line breaks, so a phrase
 * matches however the game broke its lines; in the replacement, each
 * space takes back the break the original had at that place.
 */
#include "assets.h"
#include <ctype.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct Fix { const char *from, *to; } Fix;

static const Fix g_fixes[] = {
    /* stage titles: title case */
    { "Timing is Key", "Timing Is Key" },
    { "Give It A Try!", "Give It a Try!" },
    { "Outta The Way", "Outta the Way" },
    { "Waste Not Want Not", "Waste Not, Want Not" },
    /* stage goals */
    { "You walk faster when at", "She walks faster at" },
    { "You can't throw things", "She can't throw things" },
    { "won't be surprised if far away", "won't be surprised if she's far away" },
    { "Put an egg into both baskets.", "Put an egg in each basket." },
    { "Raise up seven flags.", "Raise seven flags." },
    /* part descriptions */
    { "A bit rusted, so tends to not fall down", "A bit rusted, so it tends not to fall down" },
    { "Hand-written by", "Handwritten by" },
    { "Raises up the flag", "Raises the flag" },
    /* cutscenes */
    { "though: good, or evil?", "though: good or evil?" },
    { "you're going through a lot of trouble", "you're going to a lot of trouble" },
    { "if I asked her, too.", "if I ask her, too." },
    { "creeped up on us", "crept up on us" },
    { "what do you do in a party?", "what do you do at a party?" },
};

static bool ws(char c) { return c == ' ' || c == '\n' || c == '\r'; }

/* length of the match of pat at s (0 if none); the match's whitespace runs
   are recorded (start, length) in runs */
static size_t match_at(const char *s, const char *pat, size_t runs[][2], int *nruns)
{
    const char *p = pat, *q = s;
    *nruns = 0;
    while (*p) {
        if (*p == ' ') {
            if (!ws(*q)) return 0;
            const char *r = q;
            while (ws(*q)) q++;
            if (*nruns < 32) { runs[*nruns][0] = (size_t)(r - s); runs[*nruns][1] = (size_t)(q - r); (*nruns)++; }
            p++;
            continue;
        }
        if (*q != *p) return 0;
        p++, q++;
    }
    return (size_t)(q - s);
}

char *text_fix(char *s)
{
    if (!s) return s;
    for (size_t f = 0; f < sizeof g_fixes / sizeof g_fixes[0]; f++) {
        const Fix *fx = &g_fixes[f];
        for (size_t i = 0; s[i]; i++) {
            size_t runs[32][2];
            int nr;
            size_t m = match_at(s + i, fx->from, runs, &nr);
            if (!m) continue;
            /* build the replacement, giving each space the original run */
            size_t cap = strlen(fx->to) * 2 + (size_t)nr * 4 + 1, w = 0;
            char *rep = malloc(cap);
            if (!rep) return s;
            int k = 0;
            for (const char *t = fx->to; *t; t++) {
                if (*t == ' ') {
                    if (k < nr) {
                        memcpy(rep + w, s + i + runs[k][0], runs[k][1]);
                        w += runs[k][1];
                        k++;
                    } else {
                        rep[w++] = ' ';
                    }
                } else {
                    rep[w++] = *t;
                }
            }
            size_t tail = strlen(s + i + m);
            char *ns = malloc(i + w + tail + 1);
            if (!ns) { free(rep); return s; }
            memcpy(ns, s, i);
            memcpy(ns + i, rep, w);
            memcpy(ns + i + w, s + i + m, tail + 1);
            free(rep);
            /* callers own s (malloc'd): replace it in place when it fits */
            size_t old = strlen(s), nl = i + w + tail;
            if (nl <= old) {
                memcpy(s, ns, nl + 1);
                free(ns);
            } else {
                char *g = realloc(s, nl + 1);
                if (!g) { free(ns); return s; }
                s = g;
                memcpy(s, ns, nl + 1);
                free(ns);
            }
            i += w ? w - 1 : 0;
        }
    }
    return s;
}

void text_fix_buf(char *buf, size_t n)
{
    char *d = malloc(strlen(buf) + 1);
    if (!d) return;
    strcpy(d, buf);
    d = text_fix(d);
    snprintf(buf, n, "%s", d);
    free(d);
}

/* words the game splits with a hyphen at a line break; joined into one line
   they lose the hyphen. Other hyphens at a break belong to the word
   ("jack-in-the-box") and stay, with no space after them. */
static const char *const g_splitWords[] = { "instead", "unstable" };

static bool split_word(const char *start, const char *hy, const char *after)
{
    char w[32];
    size_t n = 0;
    for (const char *c = start; c < hy && n < sizeof w - 1; c++) w[n++] = (char)tolower((unsigned char)*c);
    for (const char *c = after; isalpha((unsigned char)*c) && n < sizeof w - 1; c++) w[n++] = (char)tolower((unsigned char)*c);
    w[n] = 0;
    for (size_t i = 0; i < sizeof g_splitWords / sizeof g_splitWords[0]; i++)
        if (!strcmp(w, g_splitWords[i])) return true;
    return false;
}

void text_join_lines(const char *in, char *out, size_t n)
{
    if (!n) return;
    size_t w = 0;
    const char *wordStart = in;
    for (const char *c = in; *c && w + 1 < n; c++) {
        if (*c == '\r') continue;
        if (*c == '\n') {
            if (w > 0 && out[w - 1] == '-') {
                const char *hy = c - 1;
                if (split_word(wordStart, hy, c + 1)) w--;   /* "in-\nstead" -> "instead" */
                continue;                                      /* "jack-in-the-\nbox" */
            }
            if (w > 0 && out[w - 1] != ' ') out[w++] = ' ';
            continue;
        }
        if (*c == ' ' && w > 0 && out[w - 1] == ' ') continue;   /* no double spaces */
        if (!isalpha((unsigned char)*c) && *c != '-') wordStart = c + 1;
        out[w++] = *c;
    }
    out[w] = 0;
}
