// Text Analysis Module for Historical Image Analyzer
class TextAnalysisUI {
    constructor() {
        this.textAnalysisPanel = document.getElementById('text-analysis-panel');
        this.extractedTextContainer = document.getElementById('extracted-text');
        this.languageInfo = document.getElementById('text-language');
        this.sentimentInfo = document.getElementById('text-sentiment');
        this.keyPhrasesList = document.getElementById('key-phrases');
        this.analyzeButton = document.getElementById('analyze-text-btn');
        this.loadingIndicator = document.getElementById('text-analysis-loading');
        this.errorContainer = document.getElementById('text-analysis-error');
        
        if (this.analyzeButton) {
            this.analyzeButton.addEventListener('click', () => this.analyzeText());
        }
    }
    
    show() {
        if (this.textAnalysisPanel) this.textAnalysisPanel.classList.remove('d-none');
    }
    
    hide() {
        if (this.textAnalysisPanel) this.textAnalysisPanel.classList.add('d-none');
    }
    
    showLoading() {
        if (this.loadingIndicator) this.loadingIndicator.classList.remove('d-none');
        if (this.analyzeButton) {
            this.analyzeButton.disabled = true;
            this.analyzeButton.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Analyzing...';
        }
        this.clearError();
    }
    
    hideLoading() {
        if (this.loadingIndicator) this.loadingIndicator.classList.add('d-none');
        if (this.analyzeButton) {
            this.analyzeButton.disabled = false;
            this.analyzeButton.innerHTML = '<i class="fas fa-search"></i> Analyze Text';
        }
    }
    
    showError(message) {
        if (this.errorContainer) {
            this.errorContainer.textContent = message;
            this.errorContainer.classList.remove('d-none');
        }
    }
    
    clearError() {
        if (this.errorContainer) {
            this.errorContainer.textContent = '';
            this.errorContainer.classList.add('d-none');
        }
    }
    
    updateResults(data) {
        if (this.extractedTextContainer) {
            this.extractedTextContainer.textContent = data.extracted_text || 'No text found';
        }
        
        if (this.languageInfo && data.analysis) {
            const langMap = {
                'en': 'English', 'es': 'Spanish', 'fr': 'French', 'de': 'German',
                'it': 'Italian', 'pt': 'Portuguese', 'ru': 'Russian', 'zh': 'Chinese',
                'ja': 'Japanese', 'ar': 'Arabic'
            };
            
            const langName = langMap[data.analysis.language] || data.analysis.language || 'Unknown';
            this.languageInfo.textContent = langName;
            
            if (data.analysis.translated_text) {
                const translatedDiv = document.createElement('div');
                translatedDiv.className = 'translated-text mt-2';
                translatedDiv.innerHTML = `
                    <div class="small text-muted">Translated to English:</div>
                    <div class="translated-content">${data.analysis.translated_text}</div>
                `;
                this.languageInfo.parentNode.appendChild(translatedDiv);
            }
        }
        
        if (this.sentimentInfo && data.analysis?.sentiment) {
            const sent = data.analysis.sentiment;
            const sentimentClass = {
                'positive': 'text-success',
                'negative': 'text-danger',
                'neutral': 'text-muted'
            }[sent.sentiment] || 'text-muted';
            
            const sentimentIcon = {
                'positive': 'fa-smile',
                'negative': 'fa-frown',
                'neutral': 'fa-meh'
            }[sent.sentiment] || 'fa-meh';
            
            this.sentimentInfo.innerHTML = `
                <i class="fas ${sentimentIcon} ${sentimentClass}"></i>
                ${sent.sentiment.charAt(0).toUpperCase() + sent.sentiment.slice(1)} 
                <small class="text-muted">(Score: ${sent.score})</small>
            `;
        }
        
        if (this.keyPhrasesList && data.analysis?.key_phrases) {
            this.keyPhrasesList.innerHTML = data.analysis.key_phrases
                .map(phrase => `<li class="list-group-item">${phrase}</li>`)
                .join('');
        }
    }
    
    async analyzeText() {
        const uploadId = this.analyzeButton?.dataset?.uploadId;
        if (!uploadId) {
            this.showError('No upload ID found');
            return;
        }
        
        this.showLoading();
        
        try {
            // First, trigger text analysis
            const analyzeResponse = await fetch(`/api/analyze-text/${uploadId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' }
            });
            
            if (!analyzeResponse.ok) {
                const error = await analyzeResponse.json();
                throw new Error(error.error || 'Failed to analyze text');
            }
            
            // Then, get the analysis results
            const resultsResponse = await fetch(`/api/text-analysis/${uploadId}`);
            if (!resultsResponse.ok) {
                const error = await resultsResponse.json();
                throw new Error(error.error || 'Failed to get analysis results');
            }
            
            const data = await resultsResponse.json();
            this.updateResults(data);
            this.show();
            
        } catch (error) {
            console.error('Error analyzing text:', error);
            this.showError(error.message || 'An error occurred while analyzing the text');
        } finally {
            this.hideLoading();
        }
    }
}

// Initialize when DOM is loaded
document.addEventListener('DOMContentLoaded', () => {
    window.textAnalysisUI = new TextAnalysisUI();
});
