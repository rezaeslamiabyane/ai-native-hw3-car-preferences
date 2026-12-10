#import <Foundation/Foundation.h>
#import <Speech/Speech.h>

int main(int argc, char **argv) {
    @autoreleasepool {
        if (argc != 2) {
            fprintf(stderr, "Expected a WAV path.\n");
            return 2;
        }
        SFSpeechRecognizer *recognizer = [[SFSpeechRecognizer alloc]
            initWithLocale:[NSLocale localeWithLocaleIdentifier:@"en-US"]];
        if (!recognizer.available || !recognizer.supportsOnDeviceRecognition) {
            fprintf(stderr, "English on-device Speech recognition is unavailable.\n");
            return 1;
        }
        NSURL *url = [NSURL fileURLWithPath:[NSString stringWithUTF8String:argv[1]]];
        SFSpeechURLRecognitionRequest *request = [[SFSpeechURLRecognitionRequest alloc] initWithURL:url];
        request.requiresOnDeviceRecognition = YES;
        request.shouldReportPartialResults = NO;
        SFSpeechRecognitionTask *task = [recognizer recognitionTaskWithRequest:request resultHandler:
            ^(SFSpeechRecognitionResult *result, NSError *error) {
                if (error) {
                    const BOOL noSpeech = [error.domain isEqualToString:@"kAFAssistantErrorDomain"] && error.code == 1110;
                    if (noSpeech) {
                        puts("{\"text\":\"\",\"uncertain\":true}");
                        exit(0);
                    }
                    fprintf(stderr, "%s\n", error.localizedDescription.UTF8String);
                    exit(1);
                }
                if (!result.isFinal) {
                    return;
                }
                SFTranscription *utterance = result.bestTranscription;
                double confidence = 0;
                for (SFTranscriptionSegment *segment in utterance.segments) {
                    confidence += segment.confidence;
                }
                BOOL uncertain = !utterance.segments.count || confidence / utterance.segments.count < 0.65;
                NSDictionary *object = @{@"text": utterance.formattedString, @"uncertain": @(uncertain)};
                NSData *json = [NSJSONSerialization dataWithJSONObject:object options:0 error:NULL];
                fwrite(json.bytes, 1, json.length, stdout);
                puts("");
                exit(0);
            }];
        [[NSRunLoop mainRunLoop] runUntilDate:[NSDate dateWithTimeIntervalSinceNow:20]];
        [task cancel];
        fprintf(stderr, "On-device transcription timed out.\n");
        return 1;
    }
}
